"""FastAPI application: authenticated local API for chats and typed requests."""

from __future__ import annotations

import asyncio
import base64
import logging
import subprocess
import time
from contextlib import asynccontextmanager
from dataclasses import dataclass, replace
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Annotated, Any, Literal

import httpx
from fastapi import Depends, FastAPI, HTTPException, Request, WebSocket
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from . import __version__
from . import attachments, cursor, motion_import, takeover, video_edit
from .auth import load_or_create_token, token_matches
from .bridge import BrowserBridge
from .voice.session import NoSpeechModel, VoiceSession
from .voice.cleanup import clean, clean_with_model
from .tasks import NotResumable, TaskBusy, TaskRunner, checkpoint_contract
from .documents.model import Document, preview
from .documents.store import DocumentStore
from .motion_graphics import MotionError
from .config import (Settings, clear_openai, clear_openrouter, load_gemini_api_key, load_openai_api_key, load_openai_model, load_openrouter_api_key,
                     save_openai, save_openrouter)
from .providers import openrouter
from .contracts import ArtifactRef, ChatDetail, ChatReply, ChatRequest, ChatSummary, CreateChat, Usage
from .db import connect, migrate
from .providers import build_provider, free_vision
from .providers.base import Message, ModelProvider, ProviderError, ProviderRequest
from .steps import describe, seconds
from .store import NotFound, Store

log = logging.getLogger("raven.agent")


class Preferences(BaseModel):
    speed: Literal["deliberate", "balanced", "fast"] = "balanced"
    shortcut: Literal["Control+Alt+R", "Control+Shift+Space", "Alt+Space", "off"] = "Control+Alt+R"
    instructions: str = Field(default="", max_length=1200)
    vision: bool = True
    live: bool = True  # D091, D095: one open connection per PC task; needs vision and a Gemini key
    notch: bool = True


class AgentBody(BaseModel):
    name: str = Field(min_length=1, max_length=40)
    instructions: str = Field(default="", max_length=2000)
    apps: list[Annotated[str, Field(min_length=1, max_length=60)]] = Field(default_factory=list, max_length=20)
    speed: Literal["deliberate", "balanced", "fast"] = "balanced"
    use_pc: bool = True
    use_chrome: bool = False
    read_files: bool = True
    background: bool = False


class NotchBody(BaseModel):
    rect: tuple[int, int, int, int] | None  # left, top, right, bottom in physical pixels; None: the notch is off
    open: bool = False


class PlaceBody(BaseModel):
    position: int = Field(ge=1, le=100)


class SteeringBody(BaseModel):
    text: str = Field(min_length=1, max_length=8000)


class ApprovalBody(BaseModel):
    decision: Literal["approve", "deny"]


class FootageBody(BaseModel):
    path: str = Field(min_length=1, max_length=2048)


class ModelChoice(BaseModel):
    provider: Literal["openai", "gemini"]


class OpenAIKey(BaseModel):
    key: str = Field(min_length=20, max_length=400)


@dataclass
class ApiError(Exception):
    status: int
    code: str
    message: str
    retryable: bool = False
    task_id: str | None = None


def _err(status: int, code: str, message: str, *, retryable: bool = False, task_id: str | None = None) -> JSONResponse:
    return JSONResponse(status_code=status, content={"error": {
        "code": code, "message": message, "retryable": retryable, "task_id": task_id}})


def create_app(settings: Settings, *, provider: ModelProvider | None = None) -> FastAPI:
    conn = connect(settings.db_path)
    applied = migrate(conn)
    if applied:
        log.info("applied migrations: %s", ", ".join(applied))
    store = Store(conn)
    token = load_or_create_token(settings.data_dir)
    if provider is None and (choice := store.model_choice()):
        settings = replace(settings, provider=choice, only=True)

    def _build() -> tuple[ModelProvider, ModelProvider]:
        """The general provider, and the PC one: with a free model that sees the screen it leads PC tasks (D097)."""
        general = build_provider(settings)
        return (general, build_provider(settings, pc=True)) if free_vision(settings) else (general, general)

    provider_error: ProviderError | None = None
    pc_provider: ModelProvider | None = None
    if provider is None:
        try:
            provider, pc_provider = _build()
        except ProviderError as exc:
            # Start anyway so the UI can show the configuration problem; requests fail with this error.
            provider_error = exc
            log.warning("model provider not ready: %s", exc.message)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        if settings.desktop_control:
            cursor.release(force=True)  # a crash mid-task may have left Raven's pointer on: give the user theirs back
            from .desktop import warm_apps

            warm_apps()
        voice.warm()
        yield
        cursor.release()
        # Graceful shutdown: running tasks pause at their next safe point and stay resumable.
        await voice.stop()
        await asyncio.to_thread(voice.models.cancel)  # an unfinished download goes on where it was next time
        await _app.state.runner.shutdown()

    app = FastAPI(title="Raven agent service", version=__version__, docs_url=None, redoc_url=None, openapi_url=None,
                  lifespan=lifespan)
    app.state.settings = settings
    app.state.store = store
    bridge = BrowserBridge()
    app.state.bridge = bridge
    docs = DocumentStore(store, settings.data_dir)
    app.state.docs = docs
    runner = TaskRunner(settings, store, docs, bridge, lambda: provider, pc_provider_fn=lambda: pc_provider)
    app.state.runner = runner
    for item in runner.recover():  # tasks a previous process left running: reconcile, make resumable
        log.warning("recovered task %s (needs user: %s)", item["task_id"], item["needs_user"])

    @app.exception_handler(ApiError)
    async def _api_error(_: Request, exc: ApiError) -> JSONResponse:
        return _err(exc.status, exc.code, exc.message, retryable=exc.retryable, task_id=exc.task_id)

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError) -> JSONResponse:
        first = exc.errors()[0] if exc.errors() else {}
        loc = ".".join(str(p) for p in first.get("loc", []) if p != "body")
        return _err(422, "invalid_request", f"{loc}: {first.get('msg', 'invalid')}".strip(": "))

    @app.exception_handler(HTTPException)
    async def _http(_: Request, exc: HTTPException) -> JSONResponse:
        return _err(exc.status_code, "http_error", str(exc.detail))

    def require_auth(request: Request) -> None:
        if not token_matches(token, request.headers.get("authorization")):
            raise ApiError(401, "unauthorized", "Missing or invalid service token.")

    @app.get("/health")
    async def health() -> dict:
        # Unauthenticated liveness probe: intentionally contains no user data or configuration.
        return {"status": "ok", "service": "raven-agent", "version": __version__}

    auth = [Depends(require_auth)]

    @app.get("/status", dependencies=auth)
    async def status() -> dict:
        return {
            "provider": provider.name if provider else settings.provider,
            "model": provider.model if provider else settings.configured_model,
            "simulated": bool(provider and provider.simulated),
            "ready": provider is not None,
            "preferences": Preferences(**store.preferences()).model_dump(),
            "screen_vision": settings.screen_vision,
            "live_ready": settings.screen_vision and settings.provider != "openai" and bool(load_gemini_api_key()),
            "desktop_control": settings.desktop_control and provider is not None and not provider.simulated,
            "problem": provider_error.message if provider_error else None,
            # Gemini only: configured primary model and request counters (network, deduped, retries,
            # rate_limited, model_switches). "model" above is the model currently in use.
            "primary_model": getattr(provider, "primary_model", None),
            "request_stats": dict(getattr(provider, "stats", None) or {}),
            "browser": bridge.info(),
            # D102: the models the user can switch between in Settings, and the one they picked.
            "model_choice": settings.provider if settings.only or settings.provider == "openai" else None,
            "models": [{"provider": "openai", "model": settings.openai_model, "ready": bool(load_openai_api_key())},
                       {"provider": "gemini", "model": settings.gemini_model,
                        "ready": bool(settings.gemini_model and load_gemini_api_key())}],
            # D078: whether the user saved an OpenAI key, and the model it unlocked. Never the key itself.
            "openai": {"configured": bool(load_openai_api_key()), "model": settings.openai_model if settings.provider == "openai" else load_openai_model()},
            "openrouter": {"configured": bool(load_openrouter_api_key())},  # D089
            "free_vision": free_vision(settings),  # D097: free OpenRouter models that see the screen drive PC tasks
        }

    @app.post("/settings/agent", dependencies=auth)
    async def preferences(body: Preferences) -> dict:
        store.save_preferences(body.model_dump())
        return body.model_dump()

    @app.get("/screen/live", dependencies=auth)
    def live_screen() -> dict:
        """The newest frame of the feed the model watches, for the live view in the app."""
        feed, task_id = runner.feed, runner.feed_task
        newest = feed.latest() if feed else None
        if newest is None:
            return {"frame": None, "looked_s": None, "task_id": task_id}
        looked = feed.looked_at
        return {"frame": base64.b64encode(newest[1]).decode("ascii"),
                "looked_s": None if looked is None else round(time.monotonic() - looked, 1), "task_id": task_id}

    @app.get("/screen/last", dependencies=auth)
    def last_screen() -> dict | None:
        """What Raven last saw in the latest PC task. In memory only: gone when the service stops."""
        last = runner.last_frame
        return last and {"frame": base64.b64encode(last["jpeg"]).decode("ascii"), "task_id": last["task_id"], "at": last["at"]}

    @app.get("/overview", dependencies=auth)
    def overview() -> dict:
        """Every unfinished task and who has the PC, for the notch and the Agents screen."""
        return {**runner.overview(), "agents": store.agents(),
                "front_fills_screen": takeover.front_fills_screen() if settings.desktop_control else False}

    @app.get("/work/finished", dependencies=auth)
    def finished_work() -> list[dict]:
        return runner.finished()

    @app.post("/overlay/notch", dependencies=auth)
    async def report_notch(body: NotchBody) -> dict:
        takeover.notch.report(body.rect, body.open)
        return {"ok": True, "in_use": takeover.notch.in_use()}

    @app.get("/apps", dependencies=auth)
    def installed_apps() -> list[str]:
        """Start menu apps an agent could be given; the ones Raven never opens are left out."""
        if not settings.desktop_control:
            return []
        from .desktop import may_open, start_apps

        try:
            return sorted({a["Name"] for a in start_apps() if may_open(a)}, key=str.casefold)
        except (OSError, ValueError, subprocess.SubprocessError):
            return []

    def agent_values(body: AgentBody) -> dict:
        values = body.model_dump()
        values["name"] = " ".join(body.name.split())
        values["instructions"] = body.instructions.strip()
        values["apps"] = list(dict.fromkeys(" ".join(a.split()) for a in body.apps if a.strip()))
        if not values["name"]:
            raise ApiError(422, "invalid_request", "Give the agent a name.")
        if values["name"].casefold() == "any agent":
            raise ApiError(422, "invalid_request", "Any agent is built in. Choose another name.")
        values["background"] = body.background and not body.use_pc  # work that needs the mouse cannot run behind it
        return values

    @app.post("/agents", dependencies=auth, status_code=201)
    async def create_agent(body: AgentBody) -> dict:
        return store.save_agent(None, agent_values(body))

    @app.post("/agents/{agent_id}", dependencies=auth)
    async def update_agent(agent_id: str, body: AgentBody) -> dict:
        try:
            return store.save_agent(agent_id, agent_values(body))
        except NotFound:
            raise ApiError(404, "agent_not_found", "This agent was deleted.")

    @app.post("/agents/{agent_id}/delete", dependencies=auth)
    async def delete_agent(agent_id: str) -> dict:
        try:
            store.delete_agent(agent_id)
        except NotFound:
            raise ApiError(404, "agent_not_found", "This agent was deleted.")
        return {"deleted": True}

    @app.post("/overlay/clear", dependencies=auth)
    async def clear_marks() -> dict:
        from . import overlay

        overlay.clear_marks()
        return {"cleared": True}

    @app.post("/session/end", dependencies=auth)
    async def end_session() -> dict:
        await voice.stop()
        await runner.shutdown()
        return {"ended": True}

    def _rebuild() -> None:
        nonlocal provider, provider_error, pc_provider
        try:
            provider, pc_provider = _build()
            provider_error = None
        except ProviderError as exc:
            provider, provider_error, pc_provider = None, exc, None

    @app.post("/settings/model", dependencies=auth)
    async def choose_model(body: ModelChoice) -> dict:
        """D102: switch models without a restart. A running task keeps the model it started with."""
        nonlocal settings
        ready = load_openai_api_key() if body.provider == "openai" else settings.gemini_model and load_gemini_api_key()
        if not ready:
            raise ApiError(400, "model_not_ready", "That model has no key or model name set up yet.")
        settings = replace(settings, provider=body.provider, only=True)
        app.state.settings = runner.settings = settings
        store.save_model_choice(body.provider)
        _rebuild()
        return {"provider": provider.name if provider else None, "model": provider.model if provider else None,
                "problem": provider_error.message if provider_error else None}

    @app.post("/settings/openai-key", dependencies=auth)
    async def set_openai_key(body: OpenAIKey) -> dict:
        key = body.key.strip()
        if any(c.isspace() for c in key) or not key.startswith("sk-"):
            raise ApiError(400, "openai_key_invalid", "That does not look like an OpenAI API key (it starts with sk-).")
        try:
            async with httpx.AsyncClient(timeout=20) as client:
                reply = await client.get(f"{settings.openai_base_url}/models", headers={"Authorization": f"Bearer {key}"})
        except httpx.HTTPError as exc:
            raise ApiError(502, "openai_unreachable", f"Raven could not reach OpenAI ({type(exc).__name__}).",
                           retryable=True) from exc
        if reply.status_code in (401, 403):
            raise ApiError(400, "openai_key_rejected", "OpenAI did not accept this key.")
        if reply.status_code != 200:
            raise ApiError(502, "openai_unreachable", f"OpenAI answered {reply.status_code} while checking the key.",
                           retryable=True)
        ids = sorted(m.get("id", "") for m in reply.json().get("data", []))
        wanted = settings.openai_model
        model = wanted if wanted in ids else None
        if model is None:
            similar = [i for i in ids if i.startswith("gpt-6")][:6] or ids[:6]
            raise ApiError(400, "openai_model_unavailable", f"This key cannot use {wanted}. It can use: "
                           + (", ".join(similar) or "no models") + ".")
        save_openai(key, model)
        _rebuild()
        return {"model": model, "provider": provider.name if provider else None,
                "problem": provider_error.message if provider_error else None}

    @app.post("/settings/openai-key/remove", dependencies=auth)
    async def remove_openai_key() -> dict:
        clear_openai()
        _rebuild()
        return {"provider": provider.name if provider else None}

    async def _openrouter(path: str, key: str | None = None) -> httpx.Response:
        try:
            async with httpx.AsyncClient(timeout=20) as client:
                return await client.get(openrouter.BASE_URL + path, headers={"Authorization": f"Bearer {key}"} if key else {})
        except httpx.HTTPError as exc:
            raise ApiError(502, "openrouter_unreachable", f"Raven could not reach OpenRouter ({type(exc).__name__}).",
                           retryable=True) from exc

    @app.get("/settings/openrouter", dependencies=auth)
    async def openrouter_info() -> dict:
        """The free models Raven uses, whether OpenRouter still offers them, and today's shared allowance."""
        key = load_openrouter_api_key()
        if not key:
            return {"configured": False, "models": [], "today": None}
        listed, mine = await asyncio.gather(_openrouter("/models"), _openrouter("/key", key))
        offered = {m.get("id") for m in listed.json().get("data", [])} if listed.status_code == 200 else None
        today = (mine.json().get("data") or {}).get("free_model_daily_requests") if mine.status_code == 200 else None
        return {"configured": True, "rejected": mine.status_code in (401, 403),
                "today": {k: today.get(k) for k in ("used", "limit", "remaining")} if today else None,
                "models": [{"id": m.id, "name": m.name, "sees": m.sees, "data": m.data,
                            "offered": offered is None or m.id in offered} for m in openrouter.chosen(settings.openrouter_models)]}

    @app.post("/settings/openrouter-key", dependencies=auth)
    async def set_openrouter_key(body: OpenAIKey) -> dict:
        key = body.key.strip()
        if any(c.isspace() for c in key) or not key.startswith("sk-or-"):
            raise ApiError(400, "openrouter_key_invalid", "That does not look like an OpenRouter API key (it starts with sk-or-).")
        reply = await _openrouter("/key", key)
        if reply.status_code in (401, 403):
            raise ApiError(400, "openrouter_key_rejected", "OpenRouter did not accept this key.")
        if reply.status_code != 200:
            raise ApiError(502, "openrouter_unreachable", f"OpenRouter answered {reply.status_code} while checking the key.",
                           retryable=True)
        save_openrouter(key)
        _rebuild()
        return {"configured": True, "problem": provider_error.message if provider_error else None}

    @app.post("/settings/openrouter-key/remove", dependencies=auth)
    async def remove_openrouter_key() -> dict:
        clear_openrouter()
        _rebuild()
        return {"configured": False}

    @app.websocket("/browser/connect")
    async def browser_connect(ws: WebSocket) -> None:
        # The native-messaging host is the only client. Same per-install token as every other route;
        # a web page cannot open this socket usefully because it cannot read the token.
        if not token_matches(token, ws.headers.get("authorization")):
            await ws.close(code=4401)
            return
        await bridge.serve(ws)

    @app.get("/chats", dependencies=auth, response_model=list[ChatSummary])
    async def list_chats() -> list[dict]:
        return store.list_chats()

    @app.post("/chats", dependencies=auth, response_model=ChatSummary, status_code=201)
    async def create_chat(body: CreateChat) -> dict:
        try:
            return store.create_chat(body.title, body.agent_id)
        except NotFound:
            raise ApiError(404, "agent_not_found", "This agent was deleted. Choose another one.")

    @app.get("/chats/{chat_id}", dependencies=auth, response_model=ChatDetail)
    async def get_chat(chat_id: str) -> dict:
        try:
            return store.get_chat(chat_id)
        except NotFound:
            raise ApiError(404, "chat_not_found", "No such chat.")

    @app.get("/chats/{chat_id}/documents", dependencies=auth)
    async def chat_documents(chat_id: str) -> list[dict]:
        try:
            store.get_chat(chat_id)
        except NotFound:
            raise ApiError(404, "chat_not_found", "No such chat.")
        return docs.list_for_chat(chat_id)

    @app.get("/chats/{chat_id}/files", dependencies=auth)
    async def chat_files(chat_id: str) -> list[dict]:
        return [{key: item[key] for key in ("id", "name", "kind")} for item in store.attachments(chat_id)]

    @app.post("/chats/{chat_id}/files", dependencies=auth, status_code=201)
    async def attach_file(chat_id: str, body: FootageBody) -> dict:
        try:
            store.get_chat(chat_id)
            agent = store.chat_agent(chat_id)
            if agent and not agent["read_files"]:
                raise ApiError(409, "files_not_allowed", f"{agent['name']} may not read files. You can allow it in Agents.")
            return store.add_attachment(chat_id, await asyncio.to_thread(attachments.read, body.path))
        except NotFound:
            raise ApiError(404, "chat_not_found", "No such chat.")
        except attachments.AttachmentError as exc:
            raise ApiError(422, "invalid_file", str(exc)) from exc

    @app.post("/files/{file_id}/remove", dependencies=auth)
    async def remove_file(file_id: str) -> dict:
        try:
            store.remove_attachment(file_id)
        except NotFound:
            raise ApiError(404, "file_not_found", "The file was already removed.")
        return {"removed": True}

    @app.get("/chats/{chat_id}/footage", dependencies=auth)
    async def get_footage(chat_id: str) -> dict | None:
        attached = docs.footage(chat_id)
        if attached is None:
            return None
        root, clips = attached
        return {"name": root.name, "count": len(clips)}

    @app.post("/chats/{chat_id}/footage", dependencies=auth, status_code=201)
    async def attach_footage(chat_id: str, body: FootageBody) -> dict:
        try:
            store.get_chat(chat_id)
            root, clips = await asyncio.to_thread(video_edit.scan_folder, body.path)
            docs.attach_footage(chat_id, root, clips)
        except NotFound:
            raise ApiError(404, "chat_not_found", "No such chat.")
        except video_edit.VideoError as exc:
            raise ApiError(422, "invalid_footage", str(exc)) from exc
        return {"name": root.name, "count": len(clips)}

    @app.post("/chats/{chat_id}/after-effects", dependencies=auth, status_code=201)
    async def import_after_effects(chat_id: str, filename: str, request: Request) -> dict:
        if not motion_import.valid_filename(filename):
            raise ApiError(422, "invalid_project", "Choose a local .aep project.")
        try:
            store.get_chat(chat_id)
        except NotFound:
            raise ApiError(404, "chat_not_found", "No such chat.")
        with TemporaryDirectory(prefix="raven-aep-import-", ignore_cleanup_errors=True) as directory:
            folder = Path(directory)
            source = folder / "source.aep"
            size = 0
            with source.open("wb") as handle:
                async for chunk in request.stream():
                    size += len(chunk)
                    if size > motion_import.MAX_PROJECT_BYTES:
                        raise ApiError(413, "file_too_large", "The AEP must be at most 64 MiB.")
                    handle.write(chunk)
            if not motion_import.is_aep(source):
                raise ApiError(422, "invalid_project", "The file is not a native After Effects project.")
            try:
                model = await asyncio.to_thread(motion_import.inspect_project, folder, filename)
                saved = docs.import_motion(chat_id, model, folder)
            except MotionError as exc:
                raise ApiError(422, exc.code, str(exc)) from exc
            except NotFound:
                raise ApiError(404, "chat_not_found", "No such chat.")
        return {key: saved[key] for key in ("id", "title", "version")}

    @app.get("/documents/{doc_id}", dependencies=auth)
    async def get_document(doc_id: str, version: int | None = None) -> dict:
        try:
            info = docs.get(doc_id, version)
        except NotFound:
            raise ApiError(404, "document_not_found", "No such document or version.")
        # Only the local desktop uses these absolute paths and integrity flags.
        response = {**info, "abs_path": str(docs.abs_path(info)), "file_ok": docs.file_ok(info)}
        if info["format"] == "aep":
            model = info["model"]
            notes = None
            if model.get("origin") == "native_project":
                response["origin"] = "native_project"
                master = next((c for c in model["compositions"] if c["id"] == model["master"]), model["compositions"][0])
                summary = (f"{master['width']} × {master['height']} · {master['fps']:g} fps · "
                           f"{master['seconds']:g} s · {len(model['compositions']) - 1} section compositions")
                notes = "\n".join(f"{sec['name']} · {sec.get('start', 0):g} s · {len(sec['layers'])} layers"
                                   + (f" · {sec['note']}" if sec.get("note") else "")
                                   for sec in model["spec"]["sections"])
            elif model.get("origin") == "imported":
                response["origin"] = "imported"
                comps = model["compositions"]
                summary = f"{model['filename']} · {len(comps)} composition{'s' if len(comps) != 1 else ''}"
                if len(comps) == 1:
                    summary += f" · {comps[0]['seconds']:g} s"
            else:
                summary = (f"{model['width']} × {model['height']} · {model['fps']} fps · "
                           f"{model['seconds']:g} s · {len(model['layers'])} layers")
                if model.get("frames") is not None:
                    summary = f"{summary} · {model['frames']} frames"
                    notes = "\n".join(f"Frame {join['frame']} · {join['applied'].replace('_', ' ')}. "
                                      f"{join['reason']} {join['fallback']}".rstrip()
                                      for join in model["joins"] if join["applied"] != "cut" or join["fallback"])
            response["preview"] = {"title": info["title"], "notes": notes, "sources": [], "tables": [], "summary": summary}
            if info.get("render_path"):
                response.update(render_abs_path=str(docs.abs_path(info, render=True)),
                                render_ok=docs.file_ok(info, render=True))
        elif info["format"] == "mp4":
            model = info["model"]
            summary = (f"{model['width']} × {model['height']} · {model['fps']} fps · {model['seconds']:.1f} s · "
                       f"{len(model['cuts'])} segments")
            response["preview"] = {"title": info["title"], "notes": model["grade"]["reason"], "sources": [],
                                   "tables": [], "summary": summary}
        else:
            response["preview"] = preview(Document.model_validate(info["model"]))
        return response

    def task_state(task: dict) -> dict:
        return {"task_id": task["id"], "chat_id": task["chat_id"], "status": task["status"],
                "reason": task["status_reason"], "resumable": task["status"] in ("paused", "waiting_for_user"),
                "result": task.get("result")}

    def task_response(task_id: str):
        """A finished task becomes a ChatReply; a failed one an error; anything else a 202 TaskState."""
        task = store.get_task(task_id)
        status_ = task["status"]
        if status_ == "completed":
            res = task.get("result") or {}
            msg = store.get_message(res["message_id"])
            return ChatReply(
                chat_id=task["chat_id"], task_id=task_id, message_id=msg["id"], text=msg["text"], provider=msg["provider"],
                model=msg["model"], simulated=bool(msg["simulated"]),
                usage=Usage(input_tokens=msg["input_tokens"], output_tokens=msg["output_tokens"]),
                browser_steps=res.get("browser_steps", 0), artifacts=[ArtifactRef(**a) for a in res.get("artifacts", [])])
        if status_ == "failed":
            err = (task.get("result") or {}).get("error") or {}
            code = err.get("code") or (task["status_reason"] or "internal").split(":")[0]
            message = err.get("message") or task["status_reason"] or "The task failed."
            kind = code.removeprefix("provider_")
            http = {"timeout": 504, "rate_limited": 429, "config": 503, "auth": 502}.get(kind, 500 if code.startswith("internal") else 502)
            raise ApiError(http, code if code.replace("_", "").isalpha() else "task_failed", message,
                           retryable=bool(err.get("retryable")), task_id=task_id)
        return JSONResponse(status_code=202, content=task_state(task))

    @app.post("/voice/clean", dependencies=auth)
    async def voice_clean(body: dict) -> dict:
        """Clean a transcript. Returns the raw text too, so the UI can always restore the original."""
        raw = body.get("text")
        if not isinstance(raw, str) or not 1 <= len(raw) <= 8000:
            raise ApiError(422, "invalid_request", "text must be 1-8000 characters.")
        r = await clean_with_model(raw, provider) if body.get("use_model") and provider is not None else clean(raw)
        return {"raw": r.raw, "text": r.text, "changed": r.changed, "changes": r.changes, "method": r.method,
                "problems": r.problems}

    voice = VoiceSession(settings, runner)
    app.state.voice = voice

    @app.post("/voice/start", dependencies=auth)
    async def voice_start(body: dict) -> dict:
        """Listen on the microphone. Speech starts, steers and stops tasks in the chat (Skydive S6); audio stays local."""

        mode = body.get("mode", "desktop")
        if mode not in ("desktop", "act"):
            raise ApiError(422, "invalid_request", "mode must be desktop or act.")
        chat_id = body.get("chat_id") or store.create_chat("Voice")["id"]
        try:
            store.get_chat(chat_id)
        except NotFound:
            raise ApiError(404, "chat_not_found", "No such chat.")
        try:
            await voice.start(chat_id, mode)
        except NoSpeechModel:
            raise ApiError(409, "voice_model_missing", "To talk, Raven first needs a speech model. It is downloaded once.")
        if voice.error:
            raise ApiError(503, "microphone_unavailable", voice.error, retryable=True)
        return voice.status()

    @app.post("/voice/stop", dependencies=auth)
    async def voice_stop_route() -> dict:
        await voice.stop()
        return voice.status()

    @app.get("/voice/model", dependencies=auth)
    async def voice_model() -> dict:
        """D094: the speech model in use, a better one for this PC if there is one, and a running download."""
        return await asyncio.to_thread(voice.models.status)

    @app.post("/voice/model/download", dependencies=auth)
    async def voice_model_download() -> dict:
        await asyncio.to_thread(voice.models.status)  # asks Windows about the graphics card once, off the event loop
        voice.download()
        return voice.models.status()

    @app.post("/voice/model/cancel", dependencies=auth)
    async def voice_model_cancel() -> dict:
        await asyncio.to_thread(voice.models.cancel)
        return voice.models.status()

    @app.get("/voice", dependencies=auth)
    async def voice_get() -> dict:
        return voice.status()

    @app.get("/tasks/{task_id}", dependencies=auth)
    async def get_task(task_id: str) -> dict:
        try:
            task = store.get_task(task_id)
        except NotFound:
            raise ApiError(404, "task_not_found", "No such task.")
        return {**task, "resumable": task["status"] in ("paused", "waiting_for_user"),
                "checkpoints": [{k: v for k, v in c.items() if k != "has_state"} for c in store.checkpoints(task_id)]}

    @app.get("/tasks/{task_id}/steps", dependencies=auth)
    def task_steps(task_id: str) -> dict:
        """What the task did, in plain words, for its details on the Agents screen."""
        try:
            task = store.get_task(task_id)
        except NotFound:
            raise ApiError(404, "task_not_found", "No such task.")
        agent = store.chat_agent(task["chat_id"])
        return {"id": task_id, "chat_id": task["chat_id"], "goal": task["goal"], "status": task["status"],
                "reason": task["status_reason"], "agent_name": agent and agent["name"],
                "seconds": seconds(task["created_at"], task["updated_at"]),
                "steps": describe(store.checkpoints(task_id), task["events"])}

    @app.get("/tasks/{task_id}/checkpoint", dependencies=auth)
    async def get_checkpoint(task_id: str) -> dict:
        try:
            return checkpoint_contract(store, task_id)
        except NotFound:
            raise ApiError(404, "task_not_found", "No such task.")

    @app.get("/chats/{chat_id}/tasks", dependencies=auth)
    async def chat_tasks(chat_id: str, active: bool = True) -> list[dict]:
        statuses = ("running", "paused", "waiting_for_user", "recovering") if active else (
            "queued", "running", "paused", "waiting_for_user", "recovering", "completed", "failed", "cancelled")
        return [task_state({**t, "result": None}) for t in store.tasks_with_status(statuses, chat_id)]

    @app.get("/events", dependencies=auth)
    async def events(after: int = 0, task_id: str | None = None, chat_id: str | None = None) -> dict:
        # Every event has a sequence number; a client that reconnects asks for events after the last one it saw.
        items = store.events_after(max(0, after), task_id=task_id, chat_id=chat_id)
        return {"events": items, "last_seq": items[-1]["seq"] if items else after}

    @app.post("/tasks/{task_id}/steer", dependencies=auth, status_code=202)
    async def steer_task(task_id: str, body: SteeringBody) -> dict:
        text = body.text.strip()
        if not text:
            raise ApiError(422, "invalid_request", "Enter an instruction.")
        try:
            status = store.task_status(task_id)
            if status == "paused":
                runner.resume(task_id)
            if not runner.steer(task_id, text):
                raise ApiError(409, "task_not_running", "Task state changed. Check the task and try again.", True)
        except NotFound:
            raise ApiError(404, "task_not_found", "No such task.")
        except (NotResumable, TaskBusy):
            raise ApiError(409, "task_busy", "Check the current task before continuing.", True)
        return task_state(store.get_task(task_id))

    @app.post("/tasks/{task_id}/pause", dependencies=auth, status_code=202)
    async def pause_task(task_id: str) -> dict:
        try:
            status_ = store.task_status(task_id)
        except NotFound:
            raise ApiError(404, "task_not_found", "No such task.")
        if not runner.pause(task_id):
            raise ApiError(409, "task_not_running", f"The task is {status_}, not running.")
        return {"task_id": task_id, "status": "pausing",
                "note": "Raven stops at the next safe point; an action already running is allowed to finish."}

    @app.post("/tasks/{task_id}/cancel", dependencies=auth, status_code=202)
    async def cancel_task(task_id: str) -> dict:
        try:
            status_ = store.task_status(task_id)
        except NotFound:
            raise ApiError(404, "task_not_found", "No such task.")
        if not runner.cancel(task_id):
            raise ApiError(409, "task_not_active", f"The task is {status_}; there is nothing to stop.")
        if status_ == "waiting_for_user" and settings.desktop_control:
            await clear_marks()  # the mark on the step that was the user's
        return {"task_id": task_id, "status": "stopping",
                "note": "Stopping does not undo changes already made in the browser or saved documents."}

    @app.post("/tasks/{task_id}/resume", dependencies=auth)
    async def resume_task(task_id: str, wait: bool = True):
        try:
            runner.resume(task_id)
        except NotFound:
            raise ApiError(404, "task_not_found", "No such task.")
        except NotResumable as exc:
            if str(exc) == "approval_pending":
                raise ApiError(409, "approval_pending", "This task is waiting for your approval: use Approve or Deny.")
            raise ApiError(409, "task_not_resumable", f"The task is {exc}; only paused or waiting tasks can resume.")
        except TaskBusy as exc:
            raise ApiError(409, "task_in_progress", "Another task is running in this chat.", task_id=str(exc))
        if not wait:
            return JSONResponse(status_code=202, content=task_state(store.get_task(task_id)))
        await runner.wait(task_id)
        return task_response(task_id)

    @app.post("/tasks/{task_id}/first", dependencies=auth)
    async def run_first(task_id: str) -> dict:
        if not runner.browser_lease.first(task_id):
            raise ApiError(409, "task_not_queued", "This task is no longer waiting for the PC.")
        return {"task_id": task_id}

    @app.post("/tasks/{task_id}/place", dependencies=auth)
    async def place_task(task_id: str, body: PlaceBody) -> dict:
        if not runner.browser_lease.place(task_id, body.position):
            raise ApiError(409, "task_not_queued", "This task is no longer waiting for the PC.")
        return {"task_id": task_id}

    @app.post("/tasks/{task_id}/skip", dependencies=auth, status_code=202)
    async def skip_step(task_id: str) -> dict:
        try:
            runner.skip(task_id)
        except NotFound:
            raise ApiError(404, "task_not_found", "No such task.")
        except NotResumable:
            raise ApiError(409, "nothing_to_skip", "This task is no longer waiting for that step.")
        except TaskBusy as exc:
            raise ApiError(409, "task_in_progress", "Another task is running in this chat.", task_id=str(exc))
        return {"task_id": task_id}

    @app.post("/tasks/{task_id}/approval", dependencies=auth, status_code=202)
    async def approve_task(task_id: str, body: ApprovalBody):
        try:
            runner.resume(task_id, decision=body.decision)
        except NotFound:
            raise ApiError(404, "task_not_found", "No such task.")
        except NotResumable as exc:
            raise ApiError(409, "not_waiting_for_approval", f"The task is not waiting for an approval ({exc}).")
        except TaskBusy as exc:
            raise ApiError(409, "task_in_progress", "Another task is running in this chat.", task_id=str(exc))
        return {"task_id": task_id}

    @app.post("/chats/{chat_id}/messages", dependencies=auth, response_model=ChatReply)
    async def send_message(chat_id: str, body: ChatRequest):
        if provider is None:
            assert provider_error is not None
            try:
                store.get_chat(chat_id)
                task_id, _ = store.begin_request(chat_id, body.text, body.mode)
            except NotFound:
                raise ApiError(404, "chat_not_found", "No such chat.")
            store.fail_request(task_id, f"provider_config: {provider_error.message}")
            raise ApiError(503, "provider_config", provider_error.message, task_id=task_id)
        try:
            task_id = runner.start(chat_id, body.text, body.mode)
        except NotFound:
            raise ApiError(404, "chat_not_found", "No such chat.")
        except TaskBusy as exc:
            raise ApiError(409, "task_in_progress", "Another task is still running in this chat; pause or stop it first.",
                           task_id=str(exc))
        if not body.wait:
            return JSONResponse(status_code=202, content=task_state(store.get_task(task_id)))
        await runner.wait(task_id)
        return task_response(task_id)

    return app
