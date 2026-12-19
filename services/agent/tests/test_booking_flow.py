"""T-WEB-27: the booking demo end to end on Raven's own fixtures (scripted model, fake bridge, real TaskRunner).

OFFLINE FIXTURE, not a real site. The bridge replays observations recorded from tests/fixtures/pages/booking-*.html
by the built extension (apps/extension/tests/record-booking-observations.test.ts), with their real `signals`.
The flow follows spec 3.5: Raven asks approval for Proceed, hands the sign-in/OTP step to the user (Raven never
touches it), then sees the payment page, locks the tab and stops.
"""
import json
from pathlib import Path

from raven_agent.bridge import BridgeError

from .test_agent_loop import ScriptedProvider
from .test_tasks import setup

OBS_DIR = Path(__file__).resolve().parents[3] / "tests" / "fixtures" / "observations"
STEPS = {  # (page, clicked label) -> next page
    ("booking-shows", "7:30 PM"): "booking-seats",
    ("booking-seats", "Open accessibility seat selection"): "booking-seats-a11y",
    ("booking-seats-a11y", "Proceed"): "booking-signin",
}


def recorded(name):
    return json.loads((OBS_DIR / f"{name}.json").read_text(encoding="utf-8"))


def eid(page, label):
    hits = [e["id"] for e in recorded(page)["elements"] if e["label"] == label]
    assert len(hits) == 1, (page, label, hits)
    return hits[0]


class BookingBridge:
    """Serves the recorded observation of whichever fixture page the 'browser' is on."""
    connected = True

    def __init__(self):
        self.calls, self.page, self.n, self.snapshot = [], None, 0, None
        self.chosen, self.payment_at = [], None

    def serve(self, page):
        self.page, self.n = page, self.n + 1
        self.snapshot = f"s{self.n}"
        if page == "booking-payment" and self.payment_at is None:
            self.payment_at = len(self.calls)  # index of the call that returned the payment observation
        return {**recorded(page), "snapshot_id": self.snapshot}

    def user_signs_in(self):
        """The user finishes sign-in (including Verify) in the browser; Raven does nothing."""
        assert self.page == "booking-signin"
        self.page = "booking-payment"

    async def call(self, method, params, timeout_s=30):
        self.calls.append((method, params))
        if method == "open_tab":
            return {"tab_id": "42", "observation": self.serve("booking-shows")}
        if method == "tab_info":
            return {"tab_id": "42"}
        if method == "focus_tab":
            return {"ok": True}
        if method == "observe":
            return self.serve(self.page)
        if method == "act":
            req = params["request"]
            obs = recorded(self.page)
            el = next((e for e in obs["elements"] if e["id"] == req["target_id"]), None)
            if self.snapshot != req["snapshot_id"] or el is None:
                return {"result": {"action_id": req["action_id"], "status": "stale", "evidence": {},
                                   "next_snapshot_id": None, "error": None}, "observation": self.serve(self.page)}
            nxt = STEPS.get((self.page, el["label"]))
            if req["action"] == "select_option":
                self.chosen.append((el["label"], req["arguments"]["option"]))
            elif el["label"].startswith("Select seat"):
                self.chosen.append(el["label"])
            ev = {"consequential": True} if nxt else {}
            new = self.serve(nxt or self.page)
            return {"result": {"action_id": req["action_id"], "status": "succeeded", "evidence": ev,
                               "next_snapshot_id": self.snapshot, "error": None}, "observation": new}
        raise BridgeError("bad_method", method)


def turns():
    shows, seats, a11y = "booking-shows", "booking-seats", "booking-seats-a11y"
    return [
        [("navigate", {"url": "https://fixture.test/booking-shows.html"})],
        [("click_element", {"target_id": eid(shows, "7:30 PM")})],
        [("click_element", {"target_id": eid(seats, "Open accessibility seat selection")})],
        [("select_option", {"target_id": eid(a11y, "Quantity"), "option": "2"}),
         ("select_option", {"target_id": eid(a11y, "Category"), "option": "Gold"}),
         ("select_option", {"target_id": eid(a11y, "Row"), "option": "C"})],
        [("click_element", {"target_id": eid(a11y, "Select seat 07 in row C")}),
         ("click_element", {"target_id": eid(a11y, "Select seat 08 in row C")})],
        [("request_approval", {"summary": "Proceed with 2 Gold seats, C7 and C8", "target_id": eid(a11y, "Proceed"), "kind": "book"})],
        # resumed with approve: re-observe, then the single approved click
        [("observe_page", {})],
        [("click_element", {"target_id": eid(a11y, "Proceed")})],
        # handover wait on sign-in; the user signs in and clicks Verify; resumed with no decision
        [("observe_page", {})],
        # payment wait; resumed, the model tries one more action
        [("click_element", {"target_id": eid("booking-payment", "Pay ₹1,200")})],
        "Reached the payment page with seats C7 and C8. Over to you.",
    ]


async def test_booking_flow_locks_at_payment_and_never_touches_signin(tmp_path):
    bridge = BookingBridge()
    runner, store, _, _, chat = setup(tmp_path, ScriptedProvider(turns()), bridge)
    tid = runner.start(chat, "book two seats for the 7:30 show", "act")

    t = await runner.wait(tid, 10)
    assert t["status"] == "waiting_for_user" and t["result"]["waiting"]["kind"] == "approval"
    assert t["result"]["waiting"]["detail"]["label"] == "Proceed"
    assert [c for c in bridge.calls if c[0] == "focus_tab"]                  # F3: the user sees the page they approve
    assert bridge.chosen == [("Quantity", "2"), ("Category", "Gold"), ("Row", "C"),
                             "Select seat 07 in row C", "Select seat 08 in row C"]
    kinds = [t["result"]["waiting"]["kind"]]
    proceed = eid("booking-seats-a11y", "Proceed")
    assert not [c for c in bridge.calls if c[0] == "act" and c[1]["request"]["target_id"] == proceed]  # not clicked before approval

    runner.resume(tid, decision="approve")
    t = await runner.wait(tid, 10)
    assert t["status"] == "waiting_for_user" and t["result"]["waiting"]["kind"] == "handover"
    kinds.append("handover")
    assert bridge.page == "booking-signin"
    bridge.user_signs_in()  # the user, not Raven; no act call is made for this

    runner.resume(tid)
    t = await runner.wait(tid, 10)
    assert t["status"] == "waiting_for_user" and t["result"]["waiting"]["kind"] == "payment"
    kinds.append("payment")
    assert t["result"]["waiting"]["detail"]["summary"] == "Proceed with 2 Gold seats, C7 and C8"  # F5: final summary
    assert bridge.payment_at is not None
    runner.resume(tid)  # tab is locked; the model's one more action must be refused
    t = await runner.wait(tid, 10)
    assert t["status"] == "completed", t
    after = bridge.calls[bridge.payment_at:]
    assert not [c for c in after if c[0] in ("act", "open_tab")]            # nothing acted after payment
    assert kinds == ["approval", "handover", "payment"]                      # 1 approval wait, 1 handover wait
    assert "payment_locked" in json.dumps(store.checkpoints(tid))             # the refused action is on record
    # Proceed was clicked exactly once; nothing on the sign-in page (Verify, the OTP box) was ever touched
    acts = [c[1]["request"] for c in bridge.calls if c[0] == "act"]
    assert [r["target_id"] for r in acts if r["action"] == "click_element"].count(eid("booking-seats-a11y", "Proceed")) == 1
    assert acts[-1]["target_id"] == eid("booking-seats-a11y", "Proceed")      # the last act in the whole run
