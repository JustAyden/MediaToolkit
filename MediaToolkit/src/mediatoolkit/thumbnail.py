"""Thumbnail selection and safe fetching (HTTP/HTTPS only, size-limited)."""

from __future__ import annotations

import logging
import urllib.error
import urllib.request
from typing import Any, List, Mapping, Optional
from urllib.parse import urlsplit

from .errors import MediaToolkitError
from .validation import is_valid_url, validate_url

logger = logging.getLogger(__name__)

MAX_THUMBNAIL_BYTES = 5 * 1024 * 1024
MAX_PREFERRED_AREA = 1280 * 1280   # avoid huge originals when a smaller large image exists
THUMBNAIL_TIMEOUT_SECONDS = 8
MAX_CANDIDATES = 4


class ThumbnailError(MediaToolkitError):
    """The thumbnail could not be downloaded."""


def pick_thumbnail_urls(info: Mapping[str, Any], limit: int = MAX_CANDIDATES) -> List[str]:
    """Candidate thumbnail URLs, best first (large but not gigantic), http(s) only."""
    candidates = []
    for t in info.get("thumbnails") or []:
        url = t.get("url")
        if not isinstance(url, str) or not is_valid_url(url):
            continue
        area = int(t.get("width") or 0) * int(t.get("height") or 0)
        candidates.append((url, area, t.get("preference") or 0))

    def key(c: tuple) -> tuple:
        _url, area, pref = c
        reasonable = 0 < area <= MAX_PREFERRED_AREA
        return (reasonable, area if reasonable else -area, pref)

    ordered: List[str] = []
    for url, _area, _pref in sorted(candidates, key=key, reverse=True):
        if url not in ordered:
            ordered.append(url)
    main = info.get("thumbnail")
    if isinstance(main, str) and is_valid_url(main) and main not in ordered:
        ordered.append(main)
    return ordered[:limit]


class _HttpOnlyRedirect(urllib.request.HTTPRedirectHandler):
    """Follow redirects only to http/https URLs."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[no-untyped-def]
        if urlsplit(newurl).scheme.lower() not in ("http", "https"):
            raise urllib.error.URLError("Redirect to a non-HTTP URL was blocked.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch_image_bytes(url: str, *, opener: Optional[Any] = None, max_bytes: int = MAX_THUMBNAIL_BYTES,
                      timeout: float = THUMBNAIL_TIMEOUT_SECONDS) -> bytes:
    """Download an image (no cookies, no credentials). Raises ThumbnailError on any problem."""
    validate_url(url)
    request = urllib.request.Request(
        url, headers={"User-Agent": "Mozilla/5.0 (MediaToolkit)", "Accept": "image/*"})
    opener = opener or urllib.request.build_opener(_HttpOnlyRedirect)
    try:
        with opener.open(request, timeout=timeout) as response:
            content_type = response.headers.get_content_type()
            if not content_type.startswith("image/") and content_type != "application/octet-stream":
                raise ThumbnailError(f"Not an image ({content_type}).")
            data = response.read(max_bytes + 1)
    except ThumbnailError:
        raise
    except Exception as exc:
        raise ThumbnailError(f"Could not download the thumbnail: {exc}") from exc
    if len(data) > max_bytes:
        raise ThumbnailError("The thumbnail is too large.")
    if not data:
        raise ThumbnailError("The thumbnail was empty.")
    return data
