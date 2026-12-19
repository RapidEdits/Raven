"""T-WEB-30: gmail_read tool wiring (scripted model, fake bridge). Email content is returned as untrusted data."""
from raven_agent.agent import MUTATING, TOOL_NAMES
from .test_agent_loop import FakeBridge, run


class GmailBridge(FakeBridge):
    def __init__(self, payload):
        super().__init__(); self.payload = payload
    async def call(self, method, params, timeout_s=30):
        if method == "gmail_read":
            self.calls.append((method, params)); return self.payload
        return await super().call(method, params, timeout_s)


def tool_texts(provider):
    return [m.text for m in provider.requests[-1].messages if m.role == "tool"]


async def test_gmail_read_wraps_payload_as_untrusted():
    bridge = GmailBridge({"mode": "list", "rows": []})
    _, provider, bridge, _ = await run([[("navigate", {"url": "https://mail.google.com/"})], [("gmail_read", {})], "done"], bridge)
    assert ("gmail_read", {"tab_id": "42"}) in bridge.calls
    assert any("untrusted_email_content" in t for t in tool_texts(provider))
    assert "gmail_read" in TOOL_NAMES and "gmail_read" not in MUTATING


async def test_gmail_read_surfaces_unsupported_layout_error():
    bridge = GmailBridge({"error": {"code": "unsupported_layout", "message": "No Gmail list or thread found on this page."}})
    _, provider, _, _ = await run([[("navigate", {"url": "https://example.com/"})], [("gmail_read", {})], "done"], bridge)
    assert any("unsupported_layout" in t for t in tool_texts(provider))


async def test_gmail_row_element_id_is_clickable_via_act():
    payload = {"mode": "list", "snapshot_id": "s9.1.abcd", "truncated": False,
               "rows": [{"row_id": "r1", "element_id": "e77", "sender": "Priya", "subject": "Team lunch", "snippet": "", "date": "", "unread": False, "attachment": False}]}
    bridge = GmailBridge(payload)
    await run([[("navigate", {"url": "https://mail.google.com/"})], [("gmail_read", {})],
               [("click_element", {"target_id": "e77"})], "done"], bridge)
    acts = [p for m, p in bridge.calls if m == "act"]
    assert acts[-1]["request"]["target_id"] == "e77"
    assert acts[-1]["request"]["snapshot_id"] == "s9.1.abcd"
