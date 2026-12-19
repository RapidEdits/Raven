"""T-VOC-01 .. T-VOC-04: transcript cleanup on the 40-utterance test set (tests/fixtures/voice/cleanup_cases.json)."""

import json
from pathlib import Path

import pytest

from raven_agent.voice.cleanup import check_preserved, clean

CASES = json.loads((Path(__file__).resolve().parents[3] / "tests" / "fixtures" / "voice" / "cleanup_cases.json")
                   .read_text(encoding="utf-8"))["cases"]


@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
def test_cleanup_case(case):
    r = clean(case["raw"])
    if case["expected"] is not None:
        assert r.text == case["expected"]
    for k in case["keep"]:
        assert k.lower() in r.text.lower(), f"lost {k!r}"
    for d in case["drop"]:
        assert d.lower() not in r.text.lower().replace(",", " ").split() or len(d.split()) > 1 and d.lower() not in r.text.lower()
    assert r.problems == []
    assert r.raw == case["raw"]  # the original is always kept, so it can be restored


def test_critical_field_preservation_rate():
    """Plan target: >= 90% preservation of critical fields on the cleanup set. Rules are deterministic, so 100%."""
    total = kept = 0
    for c in CASES:
        text = clean(c["raw"]).text.lower()
        for k in c["keep"]:
            total += 1
            kept += k.lower() in text
    assert kept / total >= 0.9
    assert kept == total


def test_check_catches_meaning_changes():
    assert check_preserved("Do not send it to Priya", "Send it to Priya") == ["1 negation word(s) were lost"]
    assert check_preserved("Pay 12000 to Acme", "Pay 1200 to Acme") == ["number '12000' was lost", "number '1200' was added"]
    assert check_preserved("Email Anil the invoice", "Email the invoice") == ["name 'Anil' was lost"]
    assert check_preserved("Tuesday, no, Wednesday", "Wednesday", ["Tuesday"]) == []


def test_ambiguous_cue_is_left_alone():
    # "no" with nothing of the same kind on both sides is meaning, not a correction.
    assert clean("No, don't delete that file").text == "No, don't delete that file"
    assert clean("Set it to 5, no more").text == "Set it to 5, no more"


class _Model:
    name, model, simulated = "scripted", "m", False

    def __init__(self, reply):
        self.reply = reply

    async def generate(self, req):
        from raven_agent.providers.base import ProviderResult
        return ProviderResult(text=self.reply, provider="scripted", model="m", simulated=False)


async def test_model_cleanup_is_accepted_only_when_meaning_is_preserved():
    from raven_agent.voice.cleanup import clean_with_model
    raw = "so um basically send the the report to Priya by Friday"
    ok = await clean_with_model(raw, _Model("Send the report to Priya by Friday"))
    assert ok.method == "rules+model" and ok.text == "Send the report to Priya by Friday"
    # The model dropped the negation: rejected, rules result used instead.
    bad = await clean_with_model("um do not pay 12000 to Acme", _Model("Pay 12000 to Acme"))
    assert bad.method == "rules" and bad.text == "do not pay 12000 to Acme"
    assert "model cleanup rejected: 1 negation word(s) were lost" in bad.changes
    # The model changed a number: rejected.
    bad2 = await clean_with_model("pay 12000 to Acme", _Model("Pay 1200 to Acme"))
    assert bad2.method == "rules" and bad2.text == "pay 12000 to Acme"


def test_voice_clean_endpoint(client):
    r = client.post("/voice/clean", json={"text": "Schedule it for Tuesday, no, Wednesday"}).json()
    assert r == {"raw": "Schedule it for Tuesday, no, Wednesday", "text": "Schedule it for Wednesday", "changed": True,
                 "changes": ["self-correction: 'Tuesday' -> 'Wednesday'"], "method": "rules", "problems": []}
    assert client.post("/voice/clean", json={"text": ""}).status_code == 422


@pytest.mark.parametrize("raw,expected", [
    ("Schedule the review for Tuesday. No, Wednesday at 4pm.", "Schedule the review for Wednesday at 4pm."),
    ("Call me at 7pm? Sorry, 8pm", "Call me at 8pm"),
])
def test_self_correction_across_sentence_punctuation(raw, expected):
    # Found by the speech-to-text evaluation: Whisper sometimes ends the sentence before the correction.
    assert clean(raw).text == expected
