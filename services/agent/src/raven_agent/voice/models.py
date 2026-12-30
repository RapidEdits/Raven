"""Speech models: which one suits this PC, and its download on first use (D094).

The installer carries no speech model. The user is shown the size and starts the download; every file is pinned to one
revision and checked against its SHA-256 before it is used. With a suitable NVIDIA card the large model runs there. Its
maths library comes from NVIDIA's own package on PyPI, so Raven never redistributes it. Any other PC gets a smaller
English model on the processor. After the download, transcription needs no network.
"""

from __future__ import annotations

import ctypes
import hashlib
import logging
import os
import shutil
import subprocess
import threading
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx

log = logging.getLogger("raven.voice")
HF = "https://huggingface.co"
GPU_MB = 6000  # total memory: the large model takes about 2 GB beside the user's own programs
CHUNK = 1 << 20


@dataclass(frozen=True)
class File:
    name: str
    url: str
    size: int
    sha256: str


@dataclass(frozen=True)
class Model:
    name: str
    title: str
    files: tuple[File, ...]
    gpu: bool = False


def _files(repo: str, revision: str, *rows: tuple[str, int, str]) -> tuple[File, ...]:
    return tuple(File(name, f"{HF}/{repo}/resolve/{revision}/{name}", size, sha) for name, size, sha in rows)


LARGE = Model("large-v3-turbo", "Large, on your graphics card", _files(
    "dropbox-dash/faster-whisper-large-v3-turbo", "0a363e9161cbc7ed1431c9597a8ceaf0c4f78fcf",
    ("config.json", 2263, "b0253ea6c0d3bea6b1e19e91a02acfd3b53f4467362efcb5a3e6b16c9b3a9b7e"),
    ("preprocessor_config.json", 340, "7ccc62c6f2765af1f3b46c00c9b5894426835a05021c8b9c01eecb6dfb542711"),
    ("tokenizer.json", 2710337, "297b13372ac43916285644fb9687add3cc62ee2a1adb60da3dc25cc94c1871fd"),
    ("vocabulary.json", 1068114, "c69260f2ab26d659b7c398f9a2b2b48ed0df16c3b47d7326782fd9cba71690c1"),
    ("model.bin", 1617884929, "e76620f83d5f5b69efd3d87e3dc180c1bd21df9fbebacfd4335e5e1efcc018da"),
), gpu=True)
SMALL = Model("small.en", "Small, on your processor", _files(
    "Systran/faster-whisper-small.en", "d1d751a5f8271d482d14ca55d9e2deeebbae577f",
    ("config.json", 2657, "666a9605530ac1f61fa8177f3702b4dacec9966749e42610839fcc32661d5fae"),
    ("tokenizer.json", 2128466, "929c5252409436dce1b38a75d1abbcb5e132d170d8e324e4e04ed915fa2d22df"),
    ("vocabulary.txt", 422309, "ff77588746d3a2595d32ab5b69ffd7b95ce2441ac57533cb66fc3eb575a115cf"),
    ("model.bin", 483545366, "62b2a45b05ee59acb4a5341b33ee35e041395d378d418a18acfe4c9e768ee37a"),
))
BLAS = File("cublas.whl", "https://files.pythonhosted.org/packages/20/e2/fc9a0e985249d873150276d5afb02e39a66817fedbf1a385724393e505ed/"
            "nvidia_cublas_cu12-12.9.2.10-py3-none-win_amd64.whl", 553162896,
            "623f43027d40d44ceadf0043f002bd25cf353e8f13ce90b9a87057019f560661")
BLAS_DLLS = ("cublas64_12.dll", "cublasLt64_12.dll")
OLDER = ("base.en",)  # what earlier copies of Raven used; still works, only less accurate


class DownloadError(Exception):
    pass


class Cancelled(Exception):
    pass


def gpu_memory_mb() -> int:
    """The largest NVIDIA card's memory, 0 without one. nvidia-smi comes with the driver."""
    exe = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "nvidia-smi.exe"
    if not exe.is_file():
        return 0
    try:
        out = subprocess.run([str(exe), "--query-gpu=memory.total", "--format=csv,noheader,nounits"], capture_output=True,
                             text=True, timeout=10, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
        return max((int(line) for line in out.split() if line.isdigit()), default=0)
    except (OSError, subprocess.SubprocessError):
        return 0


def processor_folder(root: Path) -> Path:
    """The model to read footage with, on the processor: the quicker ones first, the large one when it is the only one."""
    folders = [Path(root) / f"faster-whisper-{name}" for name in (SMALL.name, *OLDER, LARGE.name)]
    return next((f for f in folders if (f / "model.bin").is_file()), folders[0])


class SpeechModels:
    """The models on this PC, the one to use, and one download at a time."""

    def __init__(self, root: Path, configured: str = "", gpu_mb: Callable[[], int] = gpu_memory_mb) -> None:
        self.root = Path(root)
        self.configured = configured  # RAVEN_STT_MODEL: a developer's own choice, used as it is
        self._gpu_mb = gpu_mb
        self._suits: Model | None = None
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self.done = self.total = 0
        self.error: str | None = None
        self.gpu_failed = False  # the card or its driver refused the large model in this session

    # ---- what is here -------------------------------------------------------------------------------------------

    def folder(self, name: str) -> Path:
        return self.root / f"faster-whisper-{name}"

    @property
    def suits(self) -> Model:
        if self._suits is None:
            self._suits = LARGE if self._gpu_mb() >= GPU_MB else SMALL
        return SMALL if self.gpu_failed else self._suits

    def has(self, model: Model) -> bool:
        # A download becomes this folder only after every file was checked, so the names are enough.
        return (all((self.folder(model.name) / f.name).is_file() for f in model.files)
                and (not model.gpu or all((self.root / "nvidia" / n).is_file() for n in BLAS_DLLS)))

    def best(self) -> tuple[str, bool] | None:
        """(folder or model name, on the graphics card) of the most accurate usable model; None when there is none."""
        if self.configured:
            local = self.folder(self.configured)
            return (str(local) if local.is_dir() else self.configured), False
        if self.has(LARGE) and self.suits is LARGE:
            return str(self.folder(LARGE.name)), True
        for name in (SMALL.name, *OLDER):
            if (self.folder(name) / "model.bin").is_file():
                return str(self.folder(name)), False
        return None

    def status(self) -> dict[str, Any]:
        best, wanted = self.best(), self.suits
        name = Path(best[0]).name.removeprefix("faster-whisper-") if best else None
        offer = None
        if not self.configured and not self.has(wanted):
            offer = {"name": wanted.name, "title": wanted.title, "bytes": sum(f.size for f in self._missing(wanted))}
        return {"ready": best is not None, "name": name, "on_gpu": bool(best and best[1]), "offer": offer,
                "downloading": self.downloading, "done": self.done, "total": self.total, "error": self.error}

    # ---- the download -------------------------------------------------------------------------------------------

    @property
    def downloading(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    def _missing(self, model: Model) -> list[File]:
        files = [] if (self.folder(model.name) / "model.bin").is_file() else list(model.files)
        if model.gpu and not all((self.root / "nvidia" / n).is_file() for n in BLAS_DLLS):
            files.append(BLAS)
        return files

    def start(self, on_ready: Callable[[], None] = lambda: None) -> None:
        """Fetch the model that suits this PC. A stopped or broken download goes on where it was."""
        if self.downloading:
            return
        model = self.suits
        self.error, self.done, self.total = None, 0, sum(f.size for f in self._missing(model))
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, args=(model, on_ready), name="raven-speech-model", daemon=True)
        self._thread.start()

    def cancel(self, wait: float = 5.0) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(wait)

    def _run(self, model: Model, on_ready: Callable[[], None]) -> None:
        try:
            self._fetch_all(model)
        except Cancelled:
            return
        except DownloadError as exc:
            self.error = str(exc)
            return
        except (httpx.HTTPError, OSError, zipfile.BadZipFile) as exc:
            log.warning("speech model download failed: %s: %s", type(exc).__name__, str(exc)[:200])
            self.error = "The download stopped. Check the internet connection, then try again: it goes on where it was."
            return
        on_ready()

    def _fetch_all(self, model: Model) -> None:
        files = self._missing(model)
        if not files:
            return
        part = self.root / f"download-{model.name}"
        part.mkdir(parents=True, exist_ok=True)
        have = sum(p.stat().st_size for p in part.iterdir() if p.is_file())
        need = sum(f.size for f in files) - have + (900 << 20 if BLAS in files else 0)  # the library is unpacked beside it
        if shutil.disk_usage(self.root).free < need + (500 << 20):
            raise DownloadError(f"Not enough free disk space. The speech model needs about {need / 1e9:.1f} GB more.")
        with httpx.Client(follow_redirects=True, timeout=httpx.Timeout(30, connect=15)) as client:
            for file in files:
                self._fetch(client, file, part / file.name)
        if BLAS in files:
            self._unpack(part / BLAS.name)
        if any(f is not BLAS for f in files):
            target = self.folder(model.name)
            if target.exists():  # an incomplete folder: `_missing` found no model.bin in it
                shutil.rmtree(target)
            part.rename(target)
        else:
            shutil.rmtree(part)

    def _fetch(self, client: httpx.Client, file: File, path: Path) -> None:
        sha, size = hashlib.sha256(), 0
        if path.is_file():
            with path.open("rb") as old:
                while block := old.read(CHUNK):
                    if self._stop.is_set():
                        raise Cancelled
                    sha.update(block)
                    size += len(block)
        if size > file.size or size == file.size and sha.hexdigest() != file.sha256:
            path.unlink()
            sha, size = hashlib.sha256(), 0
        self.done += size
        if size < file.size:
            with client.stream("GET", file.url, headers={"Range": f"bytes={size}-"} if size else {}) as reply:
                reply.raise_for_status()
                if size and reply.status_code != 206:  # the server starts again from the beginning
                    self.done -= size
                    sha, size = hashlib.sha256(), 0
                with path.open("ab" if size else "wb") as out:
                    for block in reply.iter_bytes(CHUNK):
                        if self._stop.is_set():
                            raise Cancelled
                        size += len(block)
                        if size > file.size:
                            break
                        out.write(block)
                        sha.update(block)
                        self.done += len(block)
        if size != file.size or sha.hexdigest() != file.sha256:
            if size >= file.size:  # complete but wrong; a short file is kept, to go on from
                path.unlink(missing_ok=True)
                raise DownloadError("A downloaded file did not match its checksum and was deleted. Try again.")
            raise httpx.ReadError("short file")

    def _unpack(self, wheel: Path) -> None:
        target = self.root / "nvidia"
        target.mkdir(exist_ok=True)
        with zipfile.ZipFile(wheel) as archive:
            for member in archive.namelist():
                name = member.rsplit("/", 1)[-1]
                if name in BLAS_DLLS or "license" in name.lower():
                    with archive.open(member) as source, (target / f"{name}.part").open("wb") as out:
                        shutil.copyfileobj(source, out, CHUNK)
                    (target / f"{name}.part").replace(target / name)
        if not all((target / n).is_file() for n in BLAS_DLLS):
            raise DownloadError("NVIDIA's package does not hold the expected files.")
        wheel.unlink()

    # ---- loading --------------------------------------------------------------------------------------------------

    def load(self) -> Any:
        """The best model, ready to use. A card that refuses it is not tried again; the processor takes over."""
        from faster_whisper import WhisperModel

        from .stt import Transcriber

        best = self.best()
        if best is None:
            raise DownloadError("No speech model on this PC yet.")
        path, on_gpu = best
        if on_gpu:
            try:
                for name in reversed(BLAS_DLLS):  # loaded by full path, later found by name
                    ctypes.WinDLL(str(self.root / "nvidia" / name))
                model = WhisperModel(path, device="cuda", compute_type="int8_float16", local_files_only=True)
                ready = Transcriber(model)
                ready.warm()  # a missing library or full memory shows only when it first runs
                return ready
            except (OSError, RuntimeError, ValueError) as exc:
                log.warning("speech on the graphics card failed: %s", str(exc)[:200])
                self.gpu_failed = True
                path = (self.best() or (path, False))[0]  # a smaller model when there is one, else this one, slowly
        # Its default is four threads. More of them make the small model about a sixth faster; some stay for the user.
        threads = max(4, min(8, (os.cpu_count() or 4) * 2 // 3))
        ready = Transcriber(WhisperModel(path, device="cpu", compute_type="int8", cpu_threads=threads, local_files_only=True))
        ready.partials = Path(path).name == f"faster-whisper-{OLDER[0]}"  # the small model needs about 2 s a sentence
        return ready
