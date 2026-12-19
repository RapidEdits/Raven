"""Validate attached media and read local source metadata."""

from __future__ import annotations

import json
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from pathlib import Path

from pydantic import BaseModel, ConfigDict

MEDIA_EXTENSIONS = {".mp4", ".mov", ".mkv", ".webm", ".m4v"}
LOCAL_INPUT = ["-protocol_whitelist", "file", "-format_whitelist", "mov,matroska,webm"]


class VideoError(Exception):
    pass


class VideoModel(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


def _run(program: str, args: list[str], *, timeout: int = 45, cwd: Path | None = None) -> str:
    exe = shutil.which(program)
    if not exe:
        raise VideoError(f"{program} is required for footage editing.")
    try:
        result = subprocess.run([exe, *args], cwd=cwd, stdin=subprocess.DEVNULL, capture_output=True,
                                timeout=timeout, check=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired as exc:
        raise VideoError(f"{program} timed out processing the footage.") from exc
    except (OSError, subprocess.CalledProcessError) as exc:
        raise VideoError(f"{program} could not process one of the video files.") from exc
    return result.stdout.decode("utf-8", errors="replace")


def _probe(path: Path) -> tuple[dict, dict, list[dict]]:
    info = json.loads(_run("ffprobe", ["-v", "error", *LOCAL_INPUT, "-show_streams", "-show_format",
                                       "-of", "json", str(path)]))
    streams = info.get("streams", [])
    videos = [s for s in streams if s.get("codec_type") == "video" and not s.get("disposition", {}).get("attached_pic")]
    if not videos:
        raise VideoError("A selected video file has no video stream.")
    return info["format"], videos[0], [s for s in streams if s.get("codec_type") == "audio"]


@dataclass(frozen=True)
class Clip:
    id: str
    name: str
    seconds: float
    width: int
    height: int
    audio: bool
    video_stream: int
    size: int
    mtime_ns: int

    def path(self, root: Path) -> Path:
        candidate = root / self.name
        try:
            if candidate.is_symlink() or candidate.resolve().parent != root or not candidate.is_file():
                raise VideoError(f"{self.id} is no longer in the attached folder.")
            stat = candidate.stat()
        except OSError as exc:
            raise VideoError(f"{self.id} is no longer readable.") from exc
        if (stat.st_size, stat.st_mtime_ns) != (self.size, self.mtime_ns):
            raise VideoError(f"{self.id} changed since attachment. Attach the folder again.")
        return candidate


def scan_folder(folder: str) -> tuple[Path, list[Clip]]:
    try:
        root = Path(folder).resolve(strict=True)
        if not root.is_dir():
            raise VideoError("Choose a local folder containing video clips.")
        files = sorted((p for p in root.iterdir() if p.suffix.lower() in MEDIA_EXTENSIONS
                        and not p.is_symlink() and p.is_file()), key=lambda p: p.name.casefold())
    except (OSError, ValueError) as exc:
        raise VideoError("Raven could not read the selected footage folder.") from exc
    if not 1 <= len(files) <= 40:
        raise VideoError("Choose a folder containing 1 to 40 supported video clips.")

    def describe(item: tuple[int, Path]) -> Clip:
        i, path = item
        stat = path.stat()
        metadata, video, audio = _probe(path)
        try:
            seconds = float(video.get("duration", metadata.get("duration", "0")))
        except ValueError:
            seconds = 0
        if not 1 <= seconds <= 7200:
            raise VideoError(f"Clip {i} has an unsupported duration.")
        return Clip(f"clip_{i:02}", path.name, round(seconds, 3), video["width"], video["height"], bool(audio),
                    video["index"], stat.st_size, stat.st_mtime_ns)

    with ThreadPoolExecutor(max_workers=4) as pool:
        return root, list(pool.map(describe, enumerate(files, 1)))


def clip_records(clips: list[Clip]) -> str:
    return json.dumps([asdict(clip) for clip in clips], ensure_ascii=False)
