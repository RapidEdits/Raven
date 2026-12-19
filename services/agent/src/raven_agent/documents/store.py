"""Versioned chat artifacts and their verified files under <data dir>/artifacts."""

from __future__ import annotations

import hashlib
import json
import re
import shutil
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

from ..db import utcnow
from ..motion_graphics import MotionPlan
from ..motion_import import ImportedMotion
from ..store import NotFound, Store, new_id
from ..video_edit import Clip, clip_records
from .docx_render import write_docx
from .model import DocError, Document
from .xlsx_render import write_xlsx

if TYPE_CHECKING:
    from ..editorial import EditorialArtifact

OfficeFormat = Literal["docx", "xlsx"]


def _slug(title: str) -> str:
    s = re.sub(r"[^A-Za-z0-9]+", "-", title).strip("-").lower()
    return (s or "document")[:60]


class DocumentStore:
    def __init__(self, store: Store, data_dir: Path) -> None:
        self.store = store
        self.root = data_dir

    def attach_footage(self, chat_id: str, root: Path, clips: list[Clip]) -> None:
        with self.store.tx() as c:
            if c.execute("SELECT 1 FROM chats WHERE id = ? AND deleted_at IS NULL", (chat_id,)).fetchone() is None:
                raise NotFound(chat_id)
            c.execute("INSERT INTO footage_bins VALUES (?, ?, ?) ON CONFLICT(chat_id) DO UPDATE SET "
                      "root_path = excluded.root_path, clips_json = excluded.clips_json",
                      (chat_id, str(root), clip_records(clips)))

    def footage(self, chat_id: str) -> tuple[Path, list[Clip]] | None:
        with self.store._lock:
            row = self.store.conn.execute("SELECT root_path, clips_json FROM footage_bins WHERE chat_id = ?",
                                          (chat_id,)).fetchone()
        if row is None:
            return None
        return Path(row["root_path"]), [Clip(**clip) for clip in json.loads(row["clips_json"])]

    def _write(self, artifact_id: str, doc: Document, version: int, format: OfficeFormat) -> tuple[str, str]:
        rel = Path("artifacts") / artifact_id / f"{_slug(doc.title)}-v{version}.{format}"
        writer = write_xlsx if format == "xlsx" else write_docx
        sha = writer(doc, self.root / rel, version=version)
        return rel.as_posix(), sha

    def create(self, chat_id: str, task_id: str | None, doc: Document, summary: str = "created",
               *, format: OfficeFormat = "docx") -> dict[str, Any]:
        artifact_id = new_id("d")
        rel, sha = self._write(artifact_id, doc, 1, format)
        try:
            self._register(artifact_id, chat_id, task_id, doc, format, rel, sha, summary)
        except BaseException:
            (self.root / rel).unlink(missing_ok=True)
            raise
        return self.get(artifact_id)

    def create_motion(self, chat_id: str, task_id: str, plan: MotionPlan | EditorialArtifact, staged: Path) -> dict[str, Any]:
        artifact_id = new_id("d")
        with self._motion_files(Path("artifacts") / artifact_id, plan, 1, staged) as (project, render):
            self._register(artifact_id, chat_id, task_id, plan, "aep", project, self._hash(project),
                           "Created and rendered", render, self._hash(render))
        return self.get(artifact_id)

    def import_motion(self, chat_id: str, model: ImportedMotion, staged: Path) -> dict[str, Any]:
        artifact_id = new_id("d")
        folder = Path("artifacts") / artifact_id
        path = (folder / f"{_slug(model.title)}-v1.aep").as_posix()
        (self.root / folder).mkdir(parents=True)
        try:
            shutil.copyfile(staged / "source.aep", self.root / path)
            self._register(artifact_id, chat_id, None, model, "aep", path, self._hash(path), "Imported local project")
        except BaseException:
            (self.root / path).unlink(missing_ok=True)
            (self.root / folder).rmdir()
            raise
        return self.get(artifact_id)

    def save_motion_version(self, artifact_id: str, task_id: str, plan: MotionPlan | ImportedMotion, staged: Path,
                            *, expected_version: int, summary: str) -> dict[str, Any]:
        version = expected_version + 1
        # An interrupted write can leave an unreferenced folder. A retry gets a fresh output location.
        folder = Path("artifacts") / artifact_id / new_id("render")
        with self._motion_files(folder, plan, version, staged) as (project, render), self.store.tx() as c:
            current = self.get(artifact_id)
            if current["format"] != "aep":
                raise DocError("not_motion_graphic", "This artifact is not an After Effects project.")
            if current["version"] != expected_version:
                raise DocError("document_changed", "This project has a newer Raven version. Read it before retrying.")
            if not self.file_ok(current):
                raise DocError("file_changed_outside_raven", "The After Effects project changed outside Raven.")
            now = utcnow()
            c.execute("INSERT INTO artifact_versions (artifact_id, version, model_json, file_path, sha256, task_id, "
                      "change_summary, created_at, render_path, render_sha256) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                      (artifact_id, version, plan.model_dump_json(), project, self._hash(project), task_id,
                       summary[:500], now, render, self._hash(render)))
            c.execute("UPDATE artifacts SET current_version = ?, title = ?, updated_at = ? WHERE id = ?",
                      (version, plan.title, now, artifact_id))
            c.execute("UPDATE chats SET updated_at = ? WHERE id = ?", (now, current["chat_id"]))
        return self.get(artifact_id, version)

    @contextmanager
    def _motion_files(self, folder: Path, plan: MotionPlan | ImportedMotion | EditorialArtifact, version: int,
                      staged: Path) -> Iterator[tuple[str, str]]:
        basename = f"{_slug(plan.title)}-v{version}"
        project = (folder / f"{basename}.aep").as_posix()
        render = (folder / f"{basename}.mp4").as_posix()
        (self.root / folder).mkdir(parents=True)
        try:
            shutil.copyfile(staged / "project.aep", self.root / project)
            shutil.copyfile(staged / "render.mp4", self.root / render)
            yield project, render
        except BaseException:
            (self.root / project).unlink(missing_ok=True)
            (self.root / render).unlink(missing_ok=True)
            (self.root / folder).rmdir()
            raise

    def stage_motion_source(self, info: dict[str, Any], target: Path) -> None:
        try:
            shutil.copyfile(self.abs_path(info), target)
            with target.open("rb") as handle:
                if hashlib.file_digest(handle, "sha256").hexdigest() == info["sha256"]:
                    return
        except FileNotFoundError:
            pass
        raise DocError("file_changed_outside_raven", "The saved After Effects project is missing or changed outside Raven.")

    def _register(self, artifact_id: str, chat_id: str, task_id: str | None,
                  model: Document | MotionPlan | ImportedMotion | EditorialArtifact,
                  format: OfficeFormat | Literal["aep"], rel: str, sha: str, summary: str,
                  render: str | None = None, render_sha: str | None = None) -> None:
        now = utcnow()
        kind = "motion_graphic" if format == "aep" else "document"
        with self.store.tx() as c:
            if c.execute("SELECT 1 FROM chats WHERE id = ? AND deleted_at IS NULL", (chat_id,)).fetchone() is None:
                raise NotFound(chat_id)
            c.execute("INSERT INTO artifacts (id, chat_id, kind, title, current_version, created_at, updated_at, format) "
                      "VALUES (?, ?, ?, ?, 1, ?, ?, ?)", (artifact_id, chat_id, kind, model.title, now, now, format))
            c.execute("INSERT INTO artifact_versions (artifact_id, version, model_json, file_path, sha256, task_id, "
                      "change_summary, created_at, render_path, render_sha256) VALUES (?, 1, ?, ?, ?, ?, ?, ?, ?, ?)",
                      (artifact_id, model.model_dump_json(), rel, sha, task_id, summary[:500], now, render, render_sha))

    def save_version(self, artifact_id: str, task_id: str | None, doc: Document, summary: str,
                     *, expected_version: int | None = None) -> dict[str, Any]:
        with self.store.tx() as c:
            current = self.get(artifact_id)
            if current["format"] not in ("docx", "xlsx"):
                raise DocError("not_office_file", "Only Word or Excel files have editable tables.")
            if expected_version is not None and current["version"] != expected_version:
                raise DocError("document_changed", "This file has a newer Raven version. Read it before retrying.")
            version = current["version"] + 1
            rel, sha = self._write(artifact_id, doc, version, current["format"])
            now = utcnow()
            try:
                c.execute("INSERT INTO artifact_versions (artifact_id, version, model_json, file_path, sha256, task_id, "
                          "change_summary, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                          (artifact_id, version, doc.model_dump_json(), rel, sha, task_id, summary[:500], now))
                c.execute("UPDATE artifacts SET current_version = ?, title = ?, updated_at = ? WHERE id = ?",
                          (version, doc.title, now, artifact_id))
                c.execute("UPDATE chats SET updated_at = ? WHERE id = (SELECT chat_id FROM artifacts WHERE id = ?)",
                          (now, artifact_id))
            except BaseException:
                (self.root / rel).unlink(missing_ok=True)
                raise
        return self.get(artifact_id, version)

    def get(self, artifact_id: str, version: int | None = None) -> dict[str, Any]:
        with self.store._lock:
            art = self.store.conn.execute(
                "SELECT id, chat_id, title, current_version, created_at, updated_at, format FROM artifacts "
                "WHERE id = ? AND deleted_at IS NULL", (artifact_id,)).fetchone()
            if art is None:
                raise NotFound(artifact_id)
            v = version or art["current_version"]
            ver = self.store.conn.execute(
                "SELECT version, model_json, file_path, sha256, task_id, change_summary, created_at, render_path, render_sha256 FROM artifact_versions "
                "WHERE artifact_id = ? AND version = ?", (artifact_id, v)).fetchone()
            if ver is None:
                raise NotFound(f"{artifact_id} v{v}")
            history = self.store.conn.execute(
                "SELECT version, change_summary, task_id, created_at FROM artifact_versions WHERE artifact_id = ? "
                "ORDER BY version", (artifact_id,)).fetchall()
        model = json.loads(ver["model_json"])
        title = model.get("title", art["title"]) if art["format"] in ("aep", "mp4") else art["title"]
        return {
            "id": art["id"], "chat_id": art["chat_id"], "title": title, "version": ver["version"],
            "current_version": art["current_version"], "format": art["format"], "model": model,
            "file_path": ver["file_path"], "sha256": ver["sha256"], "change_summary": ver["change_summary"],
            "created_at": ver["created_at"], "versions": [dict(h) for h in history],
            **({"render_path": ver["render_path"], "render_sha256": ver["render_sha256"]} if ver["render_path"] else {}),
        }

    def document(self, artifact_id: str) -> Document:
        return Document.model_validate(self.get(artifact_id)["model"])

    def list_for_chat(self, chat_id: str) -> list[dict[str, Any]]:
        with self.store._lock:
            rows = self.store.conn.execute(
                "SELECT a.id, a.title, a.current_version AS version, a.updated_at, a.format, v.model_json FROM artifacts a "
                "JOIN artifact_versions v ON v.artifact_id = a.id AND v.version = a.current_version "
                "WHERE a.chat_id = ? AND a.deleted_at IS NULL ORDER BY a.updated_at DESC", (chat_id,)).fetchall()
        out = []
        for r in rows:
            model = json.loads(r["model_json"])
            out.append({"id": r["id"], "title": r["title"], "version": r["version"], "updated_at": r["updated_at"],
                        "format": r["format"],
                        **({"origin": model["origin"]} if model.get("origin") in ("imported", "native_project") else {}),
                        "tables": [{"id": t["id"], "title": t.get("title"), "columns": [c["key"] for c in t["columns"]],
                                    "rows": len(t["rows"])} for t in model.get("tables", [])]})
        return out

    def _hash(self, rel: str) -> str:
        with (self.root / rel).open("rb") as handle:
            return hashlib.file_digest(handle, "sha256").hexdigest()

    def file_ok(self, info: dict[str, Any], *, render: bool = False) -> bool:
        """The file on disk still matches the recorded hash (not edited or replaced outside Raven)."""
        rel = info.get("render_path" if render else "file_path")
        try:
            return bool(rel) and self._hash(rel) == info["render_sha256" if render else "sha256"]
        except OSError:
            return False

    def abs_path(self, info: dict[str, Any], *, render: bool = False) -> Path:
        return (self.root / info["render_path" if render else "file_path"]).resolve()
