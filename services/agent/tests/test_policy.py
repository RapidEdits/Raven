"""T-WEB-01..03: commit classifier and observation signal helpers."""
import pytest
from raven_agent.policy import control_key, handover_signal, is_commit_control, payment_signal

@pytest.mark.parametrize("label,role,submit,expected", [
    ("Send", "button", False, True), ("Book tickets", "button", False, True), ("Proceed", "button", False, True),
    ("Pay ₹1,200", "button", False, True), ("Place order", "button", False, True), ("Confirm booking", "button", False, True),
    ("PayPal", "link", False, False), ("Sender details", "button", False, False), ("Bookmarks", "link", False, False),
    ("Search", "button", True, True),  # form submit buttons are always commit controls
    ("Search", "button", False, False),
])
def test_commit_classifier(label, role, submit, expected):
    assert is_commit_control({"role": role, "label": label, "submit": submit}) is expected

def test_control_key_is_stable_per_page_and_control():
    a = control_key("https://x.test/a?b=1", {"role": "button", "label": "Send"})
    assert a == control_key("https://x.test/a?b=1", {"role": "button", "label": "Send", "id": "e9"})
    assert a != control_key("https://x.test/other", {"role": "button", "label": "Send"})

def test_signals_read_from_observation():
    obs = {"signals": {"payment": {"detected": True, "signals": ["iframe:razorpay.com"]},
                       "handover": {"detected": True, "kind": "sign_in", "reason": "Sign-in needed"}}}
    assert payment_signal(obs) == ["iframe:razorpay.com"]
    assert handover_signal(obs) == ("sign_in", "Sign-in needed")
    assert payment_signal({}) == [] and handover_signal({}) is None


@pytest.mark.parametrize("url,labels", [
    ("https://in.bookmyshow.com/order-summary/ET123/IN", ["Contact Details", "Submit"]),
    ("https://in.bookmyshow.com/order-summary/ET123/IN", ["Pay by any UPI App", "Pay by any UPI App"]),
    ("https://in.bookmyshow.com/faq", ["Pay by any UPI App", "Debit/Credit Card"]),
    ("https://example.test/order-summary/ET123/IN", ["Pay by any UPI App", "Debit/Credit Card"]),
])
def test_bookmyshow_payment_methods_do_not_match_unrelated_controls(url, labels):
    assert not payment_signal({"url": url, "elements": [
        {"role": "button", "enabled": True, "label": label} for label in labels
    ]})

def test_control_key_binds_container_and_gmail_fragment():
    send = {"role": "button", "label": "Send", "parent": "e3"}
    assert control_key("https://x.test/a", send) != control_key("https://x.test/a", {**send, "parent": "e8"})
    assert control_key("https://x.test/a", send) == control_key("https://x.test/a", {**send, "id": "e1"})
    assert control_key("https://x.test/a", send).endswith("|e3")
    a = control_key("https://mail.google.com/mail/u/0/#inbox/A", send)
    assert a != control_key("https://mail.google.com/mail/u/0/#inbox/B", send)    # Gmail views live in the fragment
    assert control_key("https://x.test/a#top", send) == control_key("https://x.test/a", send)  # elsewhere it is dropped
