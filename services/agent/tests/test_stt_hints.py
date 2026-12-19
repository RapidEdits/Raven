"""T-STT-02: name hints for local speech-to-text (D053)."""

from __future__ import annotations

import numpy as np

from raven_agent.documents.model import new_document
from raven_agent.voice import stt


def test_name_hints_extracts_capitalised_names_and_codes():
    hints = stt.name_hints(["Compare Mount Everest, K2 and Kangchenjunga", "Email Priya about the Dell laptop"])
    assert "Mount Everest" in hints
    assert "K2" in hints
    assert "Kangchenjunga" in hints
    assert "Priya" in hints
    assert "Dell" in hints
    # Sentence-initial ordinary words are not names.
    assert "Compare" not in hints and "Email" not in hints


def test_name_hints_dedupes_ranks_and_caps():
    hints = stt.name_hints(["Lenovo vs Dell", "dell is cheaper than Lenovo", "Lenovo again", "Asus"], limit=2)
    assert hints == ["Lenovo", "Dell"]  # most frequent first, case-insensitive dedupe keeps first casing


def test_name_hints_ignores_urls_and_numbers():
    hints = stt.name_hints(["See https://en.wikipedia.org/wiki/K2 for 8611 metres", "Price 65000"])
    assert hints == []


def test_document_hints_reads_titles_and_text_cells_only():
    doc = new_document(
        "Himalayan peaks",
        [{
            "id": "t1",
            "title": "Peaks in Nepal",
            "columns": [{"key": "name", "name": "Name"}, {"key": "height", "name": "Height", "type": "number"},
                        {"key": "ref", "name": "Source", "type": "url"}],
            "rows": [
                {"name": {"value": "Kangchenjunga"}, "height": {"value": 8586},
                 "ref": {"value": "https://en.wikipedia.org/wiki/Kangchenjunga"}},
                {"name": {"value": "Lhotse"}, "height": {"value": 8516}},
            ],
        }],
    )
    hints = stt.document_hints([doc])
    assert "Kangchenjunga" in hints and "Lhotse" in hints and "Nepal" in hints
    assert all("http" not in h for h in hints)


def test_prompt_is_bounded_and_empty_without_hints():
    assert stt.stt_prompt([]) is None
    p = stt.stt_prompt([f"Name{i}" for i in range(200)])
    assert p.startswith("Names: ") and len(p) <= stt.MAX_PROMPT_CHARS


class FakeModel:
    def __init__(self):
        self.calls = []

    def transcribe(self, audio, **kw):
        self.calls.append((audio, kw))

        class Seg:
            text = " Compare K2 and Kangchenjunga. "

        class Info:
            duration = 2.0

        return iter([Seg()]), Info()


def test_transcriber_passes_samples_and_hints():
    model = FakeModel()
    t = stt.Transcriber(model, mode="prompt")
    pcm = (np.zeros(16000, dtype=np.int16)).tobytes()
    out = t.transcribe_pcm(pcm, hints=["Kangchenjunga", "K2"])
    assert out.text == "Compare K2 and Kangchenjunga."
    audio, kw = model.calls[0]
    assert isinstance(audio, np.ndarray) and audio.dtype == np.float32  # never a file path (PyAV issue, D052)
    assert kw["initial_prompt"] == "Names: Kangchenjunga, K2."
    assert "hotwords" not in kw
    assert out.hints == ["Kangchenjunga", "K2"]


def test_transcriber_hotwords_mode_and_no_hints():
    model = FakeModel()
    stt.Transcriber(model, mode="hotwords").transcribe_pcm(b"\x00\x00" * 160, hints=["Priya"])
    assert model.calls[0][1]["hotwords"] == "Priya"
    stt.Transcriber(model, mode="prompt").transcribe_pcm(b"\x00\x00" * 160, hints=[])
    assert "initial_prompt" not in model.calls[1][1] and "hotwords" not in model.calls[1][1]
