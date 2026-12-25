"""Pydantic mirrors of packages/contracts/schemas (canonical). Checked by tests/test_contracts.py."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StringConstraints

IdStr = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,64}$")]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ---- chat -------------------------------------------------------------------

class ChatRequest(Strict):
    text: str = Field(min_length=1, max_length=8000)
    mode: Literal["act", "desktop", "dictate", "rewrite"] = "act"
    wait: bool = True


class TaskState(Strict):
    task_id: IdStr
    chat_id: IdStr
    status: Literal["queued", "running", "waiting_for_user", "paused", "recovering", "completed", "failed", "cancelled"]
    reason: str | None
    resumable: bool
    result: dict | None = None


class Usage(Strict):
    input_tokens: int | None = Field(default=None, ge=0)
    output_tokens: int | None = Field(default=None, ge=0)


class ArtifactRef(Strict):
    id: IdStr
    version: int = Field(ge=1)
    title: str


class ChatReply(Strict):
    chat_id: IdStr
    task_id: IdStr
    message_id: IdStr
    text: str
    provider: str
    model: str
    simulated: bool
    usage: Usage
    browser_steps: int = Field(default=0, ge=0)
    artifacts: list[ArtifactRef] = Field(default_factory=list)


class ErrorBody(Strict):
    code: str = Field(pattern=r"^[a-z_]+$")
    message: str
    retryable: bool
    task_id: str | None = None


class ErrorEnvelope(Strict):
    error: ErrorBody


class CreateChat(Strict):
    title: str | None = Field(default=None, max_length=200)
    agent_id: IdStr | None = None


class ChatSummary(Strict):
    id: str
    title: str
    created_at: str
    updated_at: str
    agent_id: str | None = None
    agent_name: str | None = None
    status: str | None = None  # of its latest task
    status_reason: str | None = None


class ChatMessage(Strict):
    id: str
    role: Literal["user", "assistant"]
    text: str
    provider: str | None
    model: str | None
    simulated: bool
    created_at: str


class ChatDetail(ChatSummary):
    messages: list[ChatMessage]


# ---- browser ----------------------------------------------------------------

class ObservedElement(Strict):
    id: str = Field(pattern=r"^e[0-9]+$")
    parent: str | None = None
    role: str
    label: str = Field(max_length=500)
    value: str | None = Field(default=None, max_length=2000)
    visible: bool
    enabled: bool
    actions: list[Literal["fill", "click", "select", "expand", "scroll"]]
    options: list[str] | None = Field(default=None, max_length=200)
    submit: bool | None = None


class ObservedTable(BaseModel):
    id: str
    caption: str | None = None
    columns: list[str]
    rows: list[list[str | None]]
    truncated: bool | None = None


class PageContent(Strict):
    headings: list[str]
    text: list[str] | None = None
    tables: list[ObservedTable]


class Omission(BaseModel):
    region: str
    reason: Literal[
        "size_cap", "cross_origin_frame", "closed_shadow_root", "canvas", "virtualised", "hidden", "sensitive"
    ]


class Completeness(Strict):
    truncated: bool
    omitted: list[Omission] | None = None


class PaymentSignals(Strict):
    detected: bool
    signals: list[Annotated[str, Field(max_length=200)]] = Field(max_length=10)


class HandoverSignal(Strict):
    detected: bool
    kind: Literal["sign_in", "otp", "captcha", "terms", "contact"] | None = None
    reason: str | None = Field(default=None, max_length=200)


class PageSignals(Strict):
    payment: PaymentSignals
    handover: HandoverSignal


class PageObservation(Strict):
    schema_version: Literal["1.0"]
    snapshot_id: str
    tab_id: str
    frame_id: str
    document_generation: int = Field(ge=0)
    url: str = Field(max_length=2048)
    title: str = Field(max_length=500)
    elements: list[ObservedElement]
    content: PageContent
    completeness: Completeness
    signals: PageSignals | None = None
    observed_at: str


ActionName = Literal[
    "observe_page", "expand_region", "navigate", "fill_element",
    "click_element", "select_option", "scroll_page", "extract_table",
]


class ActionRequest(Strict):
    task_id: IdStr
    action_id: IdStr
    snapshot_id: str
    tab_id: str
    action: ActionName
    target_id: str | None = None
    arguments: dict[str, Any]
    approved: StrictBool | None = None  # only for a click the user approved (commit gate); never coerced


class ActionResult(Strict):
    action_id: IdStr
    status: Literal["succeeded", "failed", "blocked", "stale", "uncertain"]
    evidence: dict[str, Any]
    next_snapshot_id: str | None
    error: ErrorBody | None


TaskStatus = Literal[
    "queued", "running", "waiting_for_user", "paused", "recovering", "completed", "failed", "cancelled"
]


class Checkpoint(Strict):
    task_id: IdStr
    chat_id: IdStr
    status: TaskStatus
    checkpoint_version: int = Field(ge=1)
    goal: str
    completed_steps: list[str]
    next_step: str | None
    artifact_refs: list[str]
    profile_revision: int = Field(ge=0)
    uncertain_action_ids: list[str]
