"""D075: the driven window's picture reaches the model; only the newest frame is kept."""
import base64
from raven_agent.agent import SCREEN_TAG, compact
from raven_agent.providers.base import Message
from raven_agent.providers.experiential import wire_message


def test_only_newest_screen_frame_is_kept():
    frame = lambda n: Message("user", f"{SCREEN_TAG} frame {n}", images=("QQ==",))
    kept = compact([Message("user", "task"), frame(1), Message("user", "mid"), frame(2)])
    assert [m.text for m in kept if m.text.startswith(SCREEN_TAG)] == [f"{SCREEN_TAG} frame 2"]
    assert len(kept) == 3


def test_image_message_wire_format():
    wire = wire_message(Message("user", "look", images=("QQ==",)))
    assert wire["content"][0] == {"type": "text", "text": "look"}
    assert wire["content"][1]["image_url"]["url"] == "data:image/jpeg;base64,QQ=="
    assert wire_message(Message("user", "plain"))["content"] == "plain"


def test_gemini_sends_image_part():
    from google.genai import types
    from raven_agent.providers.gemini import _content
    png = base64.b64encode(b"\xff\xd8\xff").decode()
    parts = _content(Message("user", "look", images=(png,)), types).parts
    assert parts[1].inline_data.mime_type == "image/jpeg"


def test_gemini_prefers_video_over_stills():
    from google.genai import types
    from raven_agent.providers.gemini import _content
    clip = base64.b64encode(b"\x00\x00\x00\x18ftypmp42").decode()
    parts = _content(Message("user", "look", images=("QQ==", "QQ=="), video=clip), types).parts
    assert [p.inline_data.mime_type for p in parts[1:]] == ["video/mp4", "image/jpeg"]  # video, then the sharp frame
