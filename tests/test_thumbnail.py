import io
import urllib.error
from email.message import Message

import pytest

from mediatoolkit.thumbnail import (
    ThumbnailError, _HttpOnlyRedirect, fetch_image_bytes, pick_thumbnail_urls,
)


def t(url, w=None, h=None, pref=None):
    return {"url": url, "width": w, "height": h, "preference": pref}


def test_picks_large_but_not_huge_first():
    info = {"thumbnail": "https://x/main.jpg", "thumbnails": [
        t("https://x/small.jpg", 120, 90), t("https://x/max.jpg", 1280, 720),
        t("https://x/huge.png", 3000, 3000), t("https://x/mid.jpg", 640, 480),
        t("ftp://x/evil.jpg", 1280, 720), t("javascript:alert(1)", 1280, 720), t(None)]}
    urls = pick_thumbnail_urls(info)
    assert urls[0] == "https://x/max.jpg" and urls[1] == "https://x/mid.jpg"
    assert all(u.startswith("https://") for u in urls) and len(urls) <= 4
    assert "https://x/main.jpg" in pick_thumbnail_urls(info, limit=10)


def test_only_main_thumbnail_and_none():
    assert pick_thumbnail_urls({"thumbnail": "https://x/a.jpg"}) == ["https://x/a.jpg"]
    assert pick_thumbnail_urls({}) == []
    assert pick_thumbnail_urls({"thumbnail": "not a url"}) == []


class FakeResponse:
    def __init__(self, body=b"\x89PNG....", ctype="image/png"):
        self.headers = Message()
        self.headers["Content-Type"] = ctype
        self._body = io.BytesIO(body)

    def read(self, n=-1):
        return self._body.read(n)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class FakeOpener:
    def __init__(self, response=None, exc=None):
        self.response, self.exc, self.requests = response, exc, []

    def open(self, request, timeout=None):
        self.requests.append((request, timeout))
        if self.exc:
            raise self.exc
        return self.response


def test_fetch_ok_sends_plain_request():
    opener = FakeOpener(FakeResponse())
    assert fetch_image_bytes("https://i.ytimg.com/vi/x/a.jpg", opener=opener).startswith(b"\x89PNG")
    request, timeout = opener.requests[0]
    assert timeout > 0 and "cookie" not in {k.lower() for k in request.headers}


@pytest.mark.parametrize("response,msg", [
    (FakeResponse(ctype="text/html"), "Not an image"),
    (FakeResponse(body=b"x" * 100), "too large"),
    (FakeResponse(body=b""), "empty"),
])
def test_fetch_rejects_bad_responses(response, msg):
    with pytest.raises(ThumbnailError, match=msg):
        fetch_image_bytes("https://x/a.jpg", opener=FakeOpener(response), max_bytes=50)


def test_fetch_wraps_network_errors_and_checks_url():
    with pytest.raises(ThumbnailError):
        fetch_image_bytes("https://x/a.jpg", opener=FakeOpener(exc=urllib.error.URLError("down")))
    with pytest.raises(Exception):
        fetch_image_bytes("file:///C:/secret.png", opener=FakeOpener(FakeResponse()))


def test_redirects_limited_to_http():
    handler = _HttpOnlyRedirect()
    with pytest.raises(urllib.error.URLError):
        handler.redirect_request(None, None, 302, "Found", {}, "file:///C:/x")
    with pytest.raises(urllib.error.URLError):
        handler.redirect_request(None, None, 302, "Found", {}, "ftp://host/x")
