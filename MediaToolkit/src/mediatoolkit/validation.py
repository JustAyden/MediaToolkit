"""URL validation."""

from __future__ import annotations

from urllib.parse import urlsplit

from .errors import InvalidUrlError

MAX_URL_LENGTH = 2048


def validate_url(text: str) -> str:
    """Return the stripped URL if it is an http(s) URL with a host, else raise InvalidUrlError."""
    url = (text or "").strip()
    if not url:
        raise InvalidUrlError("Please paste a URL first.")
    if len(url) > MAX_URL_LENGTH:
        raise InvalidUrlError("That URL is too long.")
    if any(ch.isspace() or ord(ch) < 32 for ch in url):
        raise InvalidUrlError("The URL must not contain spaces or line breaks.")
    try:
        parts = urlsplit(url)
        host = parts.hostname
        _ = parts.port
    except ValueError:
        raise InvalidUrlError("That does not look like a valid web address.") from None
    if parts.scheme.lower() not in ("http", "https"):
        raise InvalidUrlError("The URL must start with http:// or https://")
    if not host:
        raise InvalidUrlError("The URL is missing a host name (for example youtube.com).")
    if len(host) > 253 or host.startswith(".") or host.endswith(".") or ".." in host:
        raise InvalidUrlError("The host name in the URL is not valid.")
    return url


def is_valid_url(text: str) -> bool:
    try:
        validate_url(text)
    except InvalidUrlError:
        return False
    return True
