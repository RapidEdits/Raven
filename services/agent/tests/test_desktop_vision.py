import base64
import json

import httpx
from PIL import Image
import pytest

from raven_agent import desktop_vision
from raven_agent.desktop import DesktopError, DesktopSession


def test_window_image_is_sent_only_to_loopback_and_description_is_redacted(monkeypatch):
    client_init = {}
    calls = []

    def respond(request: httpx.Request) -> httpx.Response:
        assert request.url.host == "127.0.0.1" and request.url.port == 11435
        calls.append(request.url.path)
        if request.url.path == "/api/show":
            return httpx.Response(200, json={"details": {"format": "gguf"}, "model_info": {"local": True},
                                             "capabilities": ["vision"]})
        body = json.loads(request.content)
        assert base64.b64decode(body["messages"][-1]["images"][0]).startswith(b"\xff\xd8")
        return httpx.Response(200, json={"message": {"content": json.dumps({
            "observation": "Dark doorway followed by a moving figure. C:\\Test\\clip.mp4 @private_handle"})}})

    real_client = httpx.Client

    def make_client(**kwargs):
        client_init.update(kwargs)
        return real_client(transport=httpx.MockTransport(respond), **kwargs)

    monkeypatch.setattr(desktop_vision.httpx, "Client", make_client)
    observer = desktop_vision.LocalObserver("test:local")
    result = observer.describe(Image.new("RGB", (48, 24)), "viewer")
    assert result == "Dark doorway followed by a moving figure. [omitted] [omitted]"
    assert calls == ["/api/show", "/api/chat"]
    assert client_init["trust_env"] is False and client_init["follow_redirects"] is False


def test_trim_validates_all_three_timecodes_before_sending_inputs():
    session = object.__new__(DesktopSession)
    with pytest.raises(DesktopError, match="out point"):
        session._trim_after_effects("00:00:03:00", "00:00:02:00", "00:00:00:00")
    with pytest.raises(DesktopError, match="timecode"):
        session._trim_after_effects("00:00:02:00", "00:00:03:00", "bad")
