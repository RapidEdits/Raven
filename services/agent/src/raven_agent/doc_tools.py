"""Office tools for the agent loop: record findings, create files and edit typed tables.

Provenance rule (enforced here, not left to the model): a value may cite a URL source only if Raven observed
that page during this task, or the URL is already a source in the document being edited. Anything else is
rejected with `unverified_source`, so a document can never cite a page Raven did not read. Values the user
stated use source "user". Facts that were not found must be status "unknown", never guessed.
"""

from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
from urllib.parse import urlsplit, urlunsplit

from pydantic import ValidationError

import json

from . import desktop, reference_draft, motion_graphics, motion_import, motion_project, reference_analysis
from .video_edit import VideoError
from .documents.model import Ambiguous, DocError, Document, apply, new_document, sources
from .documents.store import DocumentStore
from .providers.base import ToolSchema
from .skills import EDITING_SKILLS_PROMPT, READ_EDITING_SKILL, read_editing_skill
from .store import NotFound

_CELL = {
    "description": "A plain value, or an object {value, status, source, note}.",
    "anyOf": [
        {"type": ["string", "number", "null"]},
        {"type": "object", "properties": {
            "value": {"type": ["string", "number", "null"]},
            "status": {"type": "string", "enum": ["known", "unknown", "inferred"]},
            "source": {"type": "string", "description": "URL of the page the value came from, or 'user'"},
            "note": {"type": "string"},
        }, "additionalProperties": False},
    ],
}
_COLUMN = {"type": "object", "properties": {
    "key": {"type": "string", "pattern": "^[a-z][a-z0-9_]{0,39}$"},
    "name": {"type": "string"},
    "type": {"type": "string", "enum": ["text", "number", "currency", "duration", "date", "url", "year"]},
    "currency": {"type": "string", "description": "ISO 4217 code, required for currency columns"},
    "unit": {"type": "string", "description": "duration: minutes|hours|days|weeks|months|years; number: optional unit"},
}, "required": ["key", "name"], "additionalProperties": False}

_TABLE = {
    "title": {"type": "string"},
    "columns": {"type": "array", "items": _COLUMN, "minItems": 1, "maxItems": 20},
    "rows": {"type": "array", "items": {"type": "object", "additionalProperties": _CELL,
                                       "description": "column key -> cell"}},
    "totals": {"type": "array", "items": {"type": "string"}},
}
_CHART = {"type": "object", "properties": {
    "category": {"type": "string"}, "value": {"type": "string"},
    "type": {"type": "string", "enum": ["column", "line", "bar"]},
}, "required": ["category", "value"], "additionalProperties": False}


def _create_schema(table: dict[str, Any]) -> dict[str, Any]:
    return {"type": "object", "properties": {
        "title": {"type": "string"}, "summary": {"type": "string"}, "notes": {"type": "string"},
        "tables": {"type": "array", "minItems": 1, "maxItems": 5, "items": {
            "type": "object", "properties": table, "required": ["columns", "rows"], "additionalProperties": False,
        }},
    }, "required": ["title", "tables"], "additionalProperties": False}


DOC_TOOLS: list[ToolSchema] = [
    ToolSchema("record_findings",
               "Write down facts you found on the CURRENT page, with its URL, before moving on (older page observations "
               "are removed from your context). Returns how many were recorded.",
               {"type": "object", "properties": {"findings": {"type": "array", "items": {"type": "object", "properties": {
                   "item": {"type": "string"}, "field": {"type": "string"}, "value": {"type": ["string", "number"]},
                   "source": {"type": "string"}, "status": {"type": "string", "enum": ["known", "inferred"]},
               }, "required": ["item", "field", "value", "source"], "additionalProperties": False}, "maxItems": 50}},
                "required": ["findings"], "additionalProperties": False}),
    ToolSchema("create_document",
               "Create a Word document with one or more typed tables. Columns have types; cells cite their source URL; "
               "facts not found are {\"status\": \"unknown\"}. Returns the document id and version.",
               _create_schema(_TABLE)),
    ToolSchema("create_workbook",
               "Create an Excel workbook with one editable, filterable table per sheet. "
               "List numeric column keys in totals for live subtotals. Optionally set chart.category and chart.value "
               "to column keys, with a numeric value column. Use the same typed cells and sources as Word. "
               "Returns its document id and version. Revise it later with edit_table.",
               _create_schema({**_TABLE, "chart": _CHART})),
    ToolSchema("edit_table",
               "Change a table in an existing document; saves a new version. ops: add_row(cells), update_cell(row, column, value "
               "or cell), remove_row(row), sort(column, order), add_column(column_def), remove_column(column), set_totals(columns). "
               "Identify a row by row_id or by match {column: value}. If the result is 'ambiguous', ask the user which row.",
               {"type": "object", "properties": {
                   "document_id": {"type": "string"},
                   "op": {"type": "string", "enum": ["add_row", "update_cell", "remove_row", "sort", "add_column", "remove_column", "set_totals"]},
                   "table_id": {"type": "string"}, "row_id": {"type": "string"},
                   "match": {"type": "object", "additionalProperties": {"type": ["string", "number"]}},
                   "column": {"type": "string"}, "value": {"type": ["string", "number", "null"]}, "cell": _CELL,
                   "cells": {"type": "object", "additionalProperties": _CELL}, "column_def": _COLUMN,
                   "order": {"type": "string", "enum": ["asc", "desc"]},
                   "columns": {"type": "array", "items": {"type": "string"}},
                   "confirm_external_change": {"type": "boolean", "description": "Only after the user agreed to continue "
                                               "although the Office file was changed outside Raven."},
               }, "required": ["document_id", "op"], "additionalProperties": False}),
    ToolSchema("read_document", "Read the current table data or After Effects composition inventory and file integrity.",
               {"type": "object", "properties": {"document_id": {"type": "string"}}, "required": ["document_id"],
                "additionalProperties": False}),
    motion_graphics.MOTION_TOOL,
    motion_graphics.MOTION_EDIT_TOOL,
    motion_project.SECTION_TOOL,
    motion_project.BUILD_TOOL,
    READ_EDITING_SKILL,
]
DOC_TOOL_NAMES = {t.name for t in DOC_TOOLS}
ARTIFACT_MUTATIONS = ({"create_document", "create_workbook", "edit_table", "render_video_edit", "desktop_ae_assemble",
                       motion_project.BUILD_TOOL.name} | motion_graphics.MOTION_TOOL_NAMES)

DOC_PROMPT = """
Office files (Word and Excel with typed tables):
- For research or comparisons, take every fact from pages you observed. Call record_findings with the page URL before leaving a page, because older observations are removed from your context.
- Recorded findings are a valid basis for the document: do NOT revisit a page just to re-check facts you already recorded. Visit each page once.
- Use create_document for Word and create_workbook for Excel. Choose column types: currency (with an ISO code such as INR or USD), duration (with a unit), number (optional unit), year (e.g. 1610), date (YYYY-MM-DD), url, text. Cite each value's page URL as its source.
- Excel tables support filters, optional totals over visible numeric rows, and optional charts. Use the user's data or verified sources, and create a chart only where it helps compare or read the data.
- A fact you could not find is {"status": "unknown"}. Never guess; an estimate must be {"status": "inferred", "note": why}.
- Use source "user" only for a value the user stated in this conversation.
- To change an existing document, use edit_table (it saves a new version). If it returns "ambiguous", ask the user which row instead of choosing. If it returns "needs_confirmation", explain and ask the user; never set confirm_external_change on your own.
- After creating or editing, tell the user the document title, version and what changed; list values left unknown.
"""
DOC_PROMPT += motion_graphics.MOTION_PROMPT + motion_project.PROJECT_PROMPT + EDITING_SKILLS_PROMPT


def norm_url(url: str) -> str:
    try:
        p = urlsplit(url.strip())
    except ValueError:
        return url
    path = p.path.rstrip("/") or "/"
    return urlunsplit((p.scheme.lower(), p.netloc.lower(), path, p.query, ""))


def _err(code: str, message: str, **extra: Any) -> dict[str, Any]:
    return {"status": "failed", "error": {"code": code, "message": message}, **extra}


class DocumentTools:
    def __init__(self, docs: DocumentStore, chat_id: str, task_id: str) -> None:
        self.docs = docs
        self.chat_id = chat_id
        self.task_id = task_id
        self.changed: dict[str, dict[str, Any]] = {}  # artifact id -> latest {id, version, title}
        # Set by PC-control tasks: the chat's attached footage and the native After Effects script launcher.
        self.footage: tuple[Path, list] | None = None
        self.launch = None

    def context(self) -> str:
        """Short list of this chat's documents for the system prompt."""
        items = self.docs.list_for_chat(self.chat_id)
        if not items:
            return ""
        lines = ["Artifacts in this chat (use read_document for saved data):"]
        for d in items[:10]:
            if d.get("origin") == "imported":
                lines.append(f"- {d['id']} (imported AEP) v{d['version']}")
                continue
            if d.get("origin") == "native_project":
                lines.append(f"- {d['id']} \"{d['title']}\" (multi-section AEP) v{d['version']}")
                continue
            tables = "; ".join(f"{t['id']} {t['title'] or ''} cols={','.join(t['columns'])} rows={t['rows']}" for t in d["tables"])
            lines.append(f"- {d['id']} \"{d['title']}\" ({d['format']}) v{d['version']}: {tables}")
        return "\n".join(lines)

    def _check_sources(self, doc: Document, visited: set[str], allowed_existing: set[str]) -> str | None:
        for url in sources(doc):
            n = norm_url(url)
            if n not in visited and n not in allowed_existing:
                return url
        return None

    def _motion(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        with TemporaryDirectory(prefix="raven-motion-", ignore_cleanup_errors=True) as staging:
            folder = Path(staging)
            if name == motion_graphics.MOTION_EDIT_TOOL.name:
                edit = motion_graphics.MotionEdit.model_validate(args)
                current = self.docs.get(edit.artifact_id)
                if current["chat_id"] != self.chat_id:
                    return _err("not_found", "No such motion graphic in this chat.")
                if current["format"] != "aep":
                    return _err("not_motion_graphic", "This artifact is not an After Effects project.")
                if current["model"].get("origin") == "native_edit":
                    return _err("native_video_edit", "Use PC control to revise this picture-edit project in After Effects.")
                if current["version"] != edit.version:
                    return _err("document_changed", "This project has a newer Raven version. Read it before retrying.")
                if current["model"].get("origin") in ("imported", "native_project"):
                    native = current["model"].get("origin") == "native_project"
                    imported = (motion_project.NativeProject if native else motion_import.ImportedMotion).model_validate(
                        current["model"])
                    plan, composition = motion_import.ImportedMotion.revise(imported, edit)
                    rendered = None
                    if edit.render_composition is not None:
                        rendered = next((c for c in plan.compositions if c.id == edit.render_composition), None)
                        if rendered is None:
                            return _err("bad_arguments", "Select a composition ID from this project to render.")
                    elif native:
                        rendered = next(c for c in plan.compositions if c.id == plan.master)
                    self.docs.stage_motion_source(current, folder / "source.aep")
                    inventory = (motion_import.render_revision(folder, composition, edit, rendered) if rendered
                                 else motion_import.render_revision(folder, composition, edit))
                    plan = plan.model_copy(update={"compositions": inventory.compositions,
                                                   "missing_footage": inventory.missing_footage,
                                                   "easing_changes": inventory.easing_changes})
                    summary = ("Updated timing and easing and rendered" if edit.easing_edits and edit.timing_edits else
                               "Updated easing and rendered" if edit.easing_edits else "Edited imported project and rendered")
                else:
                    original = motion_graphics.MotionPlan.model_validate(current["model"])
                    plan = composition = edit.apply(original)
                    self.docs.stage_motion_source(current, folder / "source.aep")
                    motion_graphics.render_motion(plan, folder, revision=edit)
                    changes = [label for label, changed in (("title", original.title != plan.title), ("text", edit.text_edits),
                                                            ("timing", edit.timing_edits or original.seconds != plan.seconds))
                               if changed]
                    summary = f"Updated {', '.join(changes)} and rendered"
                info = self.docs.save_motion_version(edit.artifact_id, self.task_id, plan, folder,
                                                     expected_version=edit.version, summary=summary)
            else:
                plan = composition = motion_graphics.MotionPlan.model_validate(args)
                motion_graphics.render_motion(plan, folder)
                info = self.docs.create_motion(self.chat_id, self.task_id, plan, folder)
        self.changed[info["id"]] = {"id": info["id"], "version": info["version"], "title": info["title"]}
        if isinstance(plan, motion_project.NativeProject):
            composition = next(c for c in plan.compositions if c.id == plan.master)
        return {"status": "succeeded", "artifact_id": info["id"], "version": info["version"],
                "title": info["title"], "format": "aep", "video_format": "mp4",
                "width": composition.width, "height": composition.height, "fps": composition.fps,
                "seconds": composition.seconds}

    def _clip(self, clip_id: str):
        if self.footage is None:
            raise motion_project.ProjectError("no_footage", "Attach the reference video folder in PC control first.")
        root, clips = self.footage
        clip = next((c for c in clips if c.id == clip_id), None)
        if clip is None:
            raise motion_project.ProjectError("not_found", "That clip is not in the attached footage.")
        try:
            return clip, clip.path(root)
        except VideoError as exc:
            raise motion_project.ProjectError("footage_unavailable", str(exc)) from exc

    def _project(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        root = self.docs.root
        if name == motion_project.SECTION_TOOL.name:
            return motion_project.stage_section(root, self.chat_id, args)
        if name == motion_project.DRAFT_TOOL.name:
            analysis = self._project(motion_project.ANALYZE_TOOL.name, {"clip": args.get("clip", "")})
            if analysis.get("status") != "succeeded":
                return analysis
            try:
                sections, build = reference_draft.draft_sections(analysis)
            except (KeyError, TypeError, ValueError) as exc:
                return _err("draft_failed", f"Raven could not draft sections from this analysis ({type(exc).__name__}).")
            motion_project.replace_draft(root, self.chat_id, sections)
            build.update(title=str(args.get("title") or "Native replica")[:80], reference_clip=args["clip"],
                         reference_audio=bool(analysis.get("audio", {}).get("audio")))
            return {"status": "succeeded", "staged_sections": [
                        {"name": s["name"], "start": s.get("start", 0), "seconds": s["seconds"],
                         "background": s.get("background"),
                         "layers": [f"{l.get('kind')}: {l['name']}" for l in s["layers"]]} for s in sections],
                    "build_settings": build,
                    "next": "Restage any section with motion_section to fix OCR text, fonts or motion, then call "
                            "motion_project_build with build_settings."}
        if name == motion_project.ANALYZE_TOOL.name:
            clip, path = self._clip(str(args.get("clip", "")))
            cache = motion_project.analysis_cache(root, self.chat_id, clip)
            try:
                return json.loads(cache.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                pass
            try:
                result = reference_analysis.analyze(path)
            except VideoError as exc:
                return _err("reference_unreadable", str(exc))
            cache.parent.mkdir(parents=True, exist_ok=True)
            cache.write_text(json.dumps(result), encoding="utf-8")
            return result
        if name == motion_project.COMPARE_TOOL.name:
            info = self.docs.get(str(args.get("artifact_id", "")))
            if info["chat_id"] != self.chat_id or info["format"] != "aep" or not info.get("render_path"):
                return _err("not_found", "No rendered After Effects project with that ID in this chat.")
            _, path = self._clip(str(args.get("clip", "")))
            times = [float(t) for t in args.get("times", [])][:16]
            try:
                rows = reference_analysis.compare_frames(path, self.docs.abs_path(info, render=True), times)
            except (VideoError, OSError, ValueError) as exc:
                return _err("compare_failed", str(exc) or "Raven could not compare the frames.")
            return {"status": "succeeded", "artifact_id": info["id"], "version": info["version"], "frames": rows,
                    "media_policy": "compared on this device; pictures were not sent"}
        build = motion_project.ProjectBuild.model_validate(args)
        spec = motion_project.compile_spec(build, motion_project.load_draft(root, self.chat_id))
        guide = self._clip(build.reference_clip)[1] if build.reference_clip else None
        with TemporaryDirectory(prefix="raven-project-", dir=root, ignore_cleanup_errors=True) as staging:
            folder = Path(staging)
            project = motion_project.render_project(spec, folder, guide=guide, launch=self.launch)
            info = self.docs.create_motion(self.chat_id, self.task_id, project, folder)
        self.changed[info["id"]] = {"id": info["id"], "version": info["version"], "title": info["title"]}
        return {"status": "succeeded", "artifact_id": info["id"], "version": info["version"], "title": info["title"],
                "format": "aep", "video_format": "mp4", "seconds": build.seconds, "fps": build.fps,
                "frames": round(build.seconds * build.fps), "master_composition": project.master,
                "compositions": motion_project.summarize(project), "render_verified": True}

    def execute(self, name: str, args: dict[str, Any], visited: set[str]) -> dict[str, Any]:
        try:
            if name == READ_EDITING_SKILL.name:
                return read_editing_skill(args) or _err("bad_arguments", "Choose a name from the installed editing skills.")
            if name in motion_graphics.MOTION_TOOL_NAMES:
                return self._motion(name, args)
            if name in motion_project.PROJECT_TOOL_NAMES or name in motion_project.REFERENCE_TOOL_NAMES:
                return self._project(name, args)

            if name == "record_findings":
                findings = args.get("findings")
                if not isinstance(findings, list) or not findings:
                    return _err("bad_arguments", "findings must be a non-empty list")
                for f in findings:
                    src = str((f or {}).get("source", ""))
                    if src != "user" and norm_url(src) not in visited:
                        return _err("unverified_source", f"{src!r} was not observed in this task; record facts only from pages you observed.")
                return {"status": "succeeded", "recorded": len(findings)}

            if name in ("create_document", "create_workbook"):
                table_defs = args.get("tables")
                if not isinstance(table_defs, list) or not 1 <= len(table_defs) <= 5 or not all(
                    isinstance(table, dict) for table in table_defs
                ):
                    return _err("bad_arguments", "An Office file needs one to five tables.")
                doc = new_document(str(args.get("title", "")), table_defs,
                                   summary=args.get("summary"), notes=args.get("notes"))
                bad = self._check_sources(doc, visited, set())
                if bad:
                    return _err("unverified_source", f"Source {bad!r} was not observed in this task. Observe it first, or mark the value unknown.")
                info = self.docs.create(self.chat_id, self.task_id, doc, format="xlsx" if name == "create_workbook" else "docx")
                self.changed[info["id"]] = {"id": info["id"], "version": info["version"], "title": info["title"]}
                return {"status": "succeeded", "document_id": info["id"], "version": info["version"], "format": info["format"],
                        "tables": [{"id": t.id, "rows": [r.row_id for r in t.rows]} for t in doc.tables]}

            doc_id = str(args.get("document_id", ""))
            info = self.docs.get(doc_id)
            if info["chat_id"] != self.chat_id:
                return _err("not_found", "No such document in this chat.")
            if name == "read_document":
                model = info["model"] if info["format"] in ("aep", "mp4") else Document.model_validate(info["model"]).model_dump()
                result = {"status": "succeeded", "document_id": doc_id, "version": info["version"],
                          "format": info["format"], "model": model}
                if info["format"] == "aep":
                    if model.get("origin") == "native_project":
                        project = motion_project.NativeProject.model_validate(model)
                        result["model"] = {"origin": "native_project", "title": project.title, "master": project.master,
                                           "compositions": motion_project.summarize(project),
                                           "sections": [{"name": sec["name"], "start": sec.get("start", 0),
                                                         "seconds": sec["seconds"], "layers": len(sec["layers"])}
                                                        for sec in project.spec["sections"]]}
                    elif model.get("origin") != "imported":
                        for number, layer in enumerate(model["layers"], 1):
                            layer["layer_number"] = number
                    result["evidence"] = {
                        "project_matches_saved_hash": self.docs.file_ok(info),
                        "render_matches_saved_hash": self.docs.file_ok(info, render=True) if info.get("render_path") else None,
                    }
                elif info["format"] == "mp4":
                    result["evidence"] = {"video_matches_saved_hash": self.docs.file_ok(info)}
                return result

            if name == "edit_table":
                if info["format"] not in ("docx", "xlsx"):
                    return _err("not_office_file", "Only Word or Excel files have editable tables.")
                doc = Document.model_validate(info["model"])
                if not self.docs.file_ok(info) and not args.get("confirm_external_change"):
                    return {"status": "needs_confirmation", "error": {"code": "file_changed_outside_raven", "message": (
                        f"The saved file for version {info['version']} was changed or removed outside Raven. Raven's edit "
                        "starts from its own saved data and will NOT include those outside changes (the changed file is "
                        "kept). Ask the user whether to continue; if they agree, repeat with confirm_external_change.")}}
                op = str(args.get("op", ""))
                new_doc, summary = apply(doc, op, args)
                existing = {norm_url(u) for u in sources(doc)}
                bad = self._check_sources(new_doc, visited, existing)
                if bad:
                    return _err("unverified_source", f"Source {bad!r} was not observed in this task.")
                saved = self.docs.save_version(doc_id, self.task_id, new_doc, summary, expected_version=info["version"])
                self.changed[doc_id] = {"id": doc_id, "version": saved["version"], "title": saved["title"]}
                return {"status": "succeeded", "document_id": doc_id, "version": saved["version"], "change": summary}
        except Ambiguous as exc:
            return {"status": "ambiguous", "error": {"code": exc.code, "message": exc.message}, **exc.detail}
        except DocError as exc:
            return _err(exc.code, exc.message, **exc.detail)
        except ValidationError as exc:
            first = exc.errors()[0]
            loc = ".".join(str(p) for p in first.get("loc", ()))
            return _err("bad_arguments", f"{loc}: {first.get('msg')}".strip(": "))
        except NotFound:
            return _err("not_found", "No such document.")
        except motion_graphics.MotionError as exc:
            return _err(exc.code, str(exc))
        except (desktop.DesktopError, VideoError) as exc:
            # After Effects can be busy, unfocused or mid-dialog; let the model observe and retry instead of failing the task.
            return _err("native_edit_interrupted", str(exc))
        return _err("unknown_tool", name)

