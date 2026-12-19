"""T-CON-01: shared examples validate against the canonical JSON Schemas and the Pydantic mirrors."""

import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator
from referencing import Registry, Resource

from raven_agent import contracts as c

ROOT = Path(__file__).resolve().parents[3] / "packages" / "contracts"
SCHEMAS = {p.name: json.loads(p.read_text(encoding="utf-8")) for p in (ROOT / "schemas").glob("*.schema.json")}
REGISTRY = Registry().with_resources(
    (s["$id"], Resource.from_contents(s)) for s in SCHEMAS.values()
)

MODEL_FOR = {
    "chat-request": c.ChatRequest, "chat-reply": c.ChatReply, "error": c.ErrorEnvelope,
    "page-observation": c.PageObservation, "action-request": c.ActionRequest,
    "action-result": c.ActionResult, "checkpoint": c.Checkpoint, "task-state": c.TaskState,
}


def validator(name: str) -> Draft202012Validator:
    return Draft202012Validator(SCHEMAS[f"{name}.schema.json"], registry=REGISTRY)


def test_schemas_are_valid():
    assert set(SCHEMAS) == {f"{n}.schema.json" for n in MODEL_FOR}
    for s in SCHEMAS.values():
        Draft202012Validator.check_schema(s)


@pytest.mark.parametrize("path", sorted((ROOT / "examples").glob("*.json")), ids=lambda p: p.name)
def test_example_matches_schema_and_model(path):
    name = path.name.split(".")[0]
    data = json.loads(path.read_text(encoding="utf-8"))
    errors = list(validator(name).iter_errors(data))
    assert not errors, [e.message for e in errors]
    MODEL_FOR[name].model_validate(data)


@pytest.mark.parametrize("name,bad", [
    ("action-request", {"task_id": "t", "action_id": "a", "snapshot_id": "s", "tab_id": "t", "action": "run_shell", "arguments": {}}),
    ("action-result", {"action_id": "a", "status": "probably_fine", "evidence": {}, "next_snapshot_id": None, "error": None}),
    ("chat-request", {"text": "x", "unexpected": True}),
    ("checkpoint", {"task_id": "t", "chat_id": "c", "status": "done", "checkpoint_version": 1, "goal": "",
                    "completed_steps": [], "next_step": None, "artifact_refs": [], "profile_revision": 0, "uncertain_action_ids": []}),
])
def test_schema_and_model_both_reject(name, bad):
    assert list(validator(name).iter_errors(bad))
    with pytest.raises(Exception):
        MODEL_FOR[name].model_validate(bad)


def test_action_request_approved_is_a_strict_optional_bool():
    """T-WEB-46: `approved` is never coerced ("yes" is not True); it stays optional."""
    base = {"task_id": "t", "action_id": "a", "snapshot_id": "s", "tab_id": "t", "action": "click_element", "arguments": {}}
    assert c.ActionRequest.model_validate(base).approved is None
    assert c.ActionRequest.model_validate({**base, "approved": True}).approved is True
    for bad in ("yes", "true", 1):
        with pytest.raises(Exception):
            c.ActionRequest.model_validate({**base, "approved": bad})
        assert list(validator("action-request").iter_errors({**base, "approved": bad}))
