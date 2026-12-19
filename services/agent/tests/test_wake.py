"""T-WAKE-00: the Vosk wake detector on freshly synthesised audio (Windows SAPI). Skipped if the model is absent."""

import os
import wave
from pathlib import Path

import pytest

MODEL = Path(os.environ.get("LOCALAPPDATA", "")) / "Raven" / "models" / "vosk-model-small-en-us-0.15"
pytestmark = pytest.mark.skipif(not MODEL.is_dir(), reason="Vosk model not installed (see docs/test-plan.md)")


def _pcm(tmp_path: Path, text: str) -> bytes:
    from raven_agent.spikes.synth_corpus import speak_to_wav

    p = tmp_path / "s.wav"
    speak_to_wav(text, p, "Zira", 0)
    with wave.open(str(p), "rb") as w:
        assert w.getframerate() == 16000 and w.getnchannels() == 1
        return w.readframes(w.getnframes())


def _detect(pcm: bytes) -> int:
    from raven_agent.voice.wake import VoskWake

    det = VoskWake(MODEL, min_conf=0.7, vocab="decoys")
    hits = sum(det.feed(pcm[i:i + 3200]) for i in range(0, len(pcm), 3200))
    return hits + det.flush()


def test_raven_wakes(tmp_path):
    assert _detect(_pcm(tmp_path, "Raven, open Wikipedia")) == 1


def test_decoy_vocabulary_absorbs_a_sound_alike(tmp_path):
    assert _detect(_pcm(tmp_path, "heaven")) == 0
