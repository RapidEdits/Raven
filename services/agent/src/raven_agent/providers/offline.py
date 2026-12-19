"""Labelled offline fixture provider.

Used for deterministic tests and as an explicitly labelled demo backup when the network is unavailable.
It never pretends to be a live model: every reply carries the [OFFLINE FIXTURE] prefix and simulated=True.
Select it only by setting RAVEN_PROVIDER=offline_fixture.
"""

from __future__ import annotations

from .base import ProviderError, ProviderRequest, ProviderResult

PREFIX = "[OFFLINE FIXTURE]"


class OfflineFixtureProvider:
    name = "offline_fixture"
    model = "offline-fixture-v1"
    simulated = True

    def __init__(self, *, fail_with: ProviderError | None = None) -> None:
        self._fail_with = fail_with

    async def generate(self, request: ProviderRequest) -> ProviderResult:
        if self._fail_with is not None:
            raise self._fail_with
        last_user = next((m.text for m in reversed(request.messages) if m.role == "user"), "")
        turns = sum(1 for m in request.messages if m.role == "user")
        text = (
            f"{PREFIX} No model was called. Received {len(last_user)} characters "
            f"(turn {turns} of this chat): \"{last_user[:200]}\""
        )
        return ProviderResult(text=text, provider=self.name, model=self.model, simulated=True)
