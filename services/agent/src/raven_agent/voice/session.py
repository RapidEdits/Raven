"""One local microphone, one cached decoder. Never wait for Whisper to begin capture."""

import asyncio
import logging

from .live import Listener, VoiceDriver
from .models import SpeechModels

log = logging.getLogger(__name__)


def _load(models: SpeechModels):
    return models.load()


def _prepare_audio() -> None:
    import sounddevice  # initialise PortAudio without opening the microphone


class NoSpeechModel(Exception):
    """Nothing on this PC can turn speech into text yet; the user is offered the download."""


class VoiceSession:
    def __init__(self, settings, runner):
        self.models = SpeechModels(settings.data_dir / "models", settings.stt_model)
        self.runner = runner
        self.lock = asyncio.Lock()
        self.decoder = None
        self.listener: Listener | None = None
        self.error: str | None = None
        self.opening = False

    def warm(self):
        asyncio.create_task(self._warm())

    async def _warm(self):
        if await asyncio.to_thread(self.models.best):  # asking Windows about the graphics card takes a moment
            asyncio.create_task(self._prepare())
            self._load_decoder()

    def download(self):
        """Fetch the model that suits this PC, then use it from the next time the microphone opens."""
        loop = asyncio.get_running_loop()

        def ready():
            self.decoder = None
            self._load_decoder()

        self.models.start(lambda: loop.call_soon_threadsafe(ready))

    async def _prepare(self):
        try:
            await asyncio.to_thread(_prepare_audio)
        except Exception:
            log.warning("Audio initialisation failed. Listen will retry.")

    def _load_decoder(self):
        if self.decoder is None or (self.decoder.done() and self.decoder.exception()):
            self.decoder = asyncio.create_task(asyncio.to_thread(_load, self.models))
            # Retrieve warm-up errors even when Listen is never pressed. A later start retries.
            self.decoder.add_done_callback(lambda task: None if task.cancelled() else task.exception())

    async def _fail(self, listener, message):
        async with self.lock:
            if self.listener is listener:
                self.error = message
                await self._close()

    async def _close(self):
        listener, self.listener = self.listener, None
        if listener:
            driver = listener.driver
            if driver.started_text and driver._running():
                self.runner.cancel(driver.task, "listening ended before the request was complete")
            elif driver._running():
                self.runner.hold(driver.task, 0)
            try:
                await asyncio.to_thread(listener.stop)
            except Exception:
                log.exception("Could not close the microphone")

    async def stop(self):
        async with self.lock:
            await self._close()
            self.error = None

    async def start(self, chat_id, mode):
        if not await asyncio.to_thread(self.models.best):
            raise NoSpeechModel
        async with self.lock:
            if self.listener and self.listener.driver.chat_id == chat_id and self.listener.driver.mode == mode:
                return
            await self._close()
            self.error = None
            self._load_decoder()
            loop = asyncio.get_running_loop()
            driver = VoiceDriver(self.runner, chat_id, mode)

            def deliver(callback):
                if self.listener is listener:
                    try:
                        callback()
                    except Exception:
                        log.exception("Voice command failed")
                        asyncio.create_task(self._fail(listener, "Voice command failed. Try Listen again."))

            def fail(message):
                loop.call_soon_threadsafe(lambda: asyncio.create_task(self._fail(listener, message)))

            listener = Listener(None, driver, lambda callback: loop.call_soon_threadsafe(deliver, callback))
            listener.on_error = fail
            self.listener = listener
            self.opening = True
            try:
                await asyncio.to_thread(listener.start_microphone)
            except Exception as exc:
                await self._close()
                self.error = ("Cannot open the microphone. Check the default input device and allow desktop apps "
                              "in Windows Settings > Privacy & security > Microphone. " + str(exc))
            finally:
                self.opening = False
            if self.listener:
                if self.decoder.done() and not self.decoder.exception():
                    listener.connect(self.decoder.result())
                else:
                    asyncio.create_task(self._connect(listener))

    async def _connect(self, listener):
        try:
            decoder = await self.decoder
        except Exception:
            await self._fail(listener, "Raven could not start its speech model. Download it again in Settings.")
            return
        if self.listener is listener:
            listener.connect(decoder)

    def status(self):
        listener = self.listener
        driver = listener.driver if listener else None
        return {"listening": bool(listener and not self.opening), "opening": self.opening,
                "level": round(getattr(listener, "level", 0.0), 2) if listener else 0.0,
                "loading": bool(listener and listener.transcriber is None), "error": self.error,
                "chat_id": driver.chat_id if driver else None, "mode": driver.mode if driver else None,
                "partial": driver.partial if driver else "", "task_id": driver.task if driver else None,
                "events": [{k: e[k] for k in ("kind", "text", "task_id")} for e in (driver.log[-10:] if driver else [])]}
