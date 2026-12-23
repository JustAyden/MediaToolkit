import pytest

from mediatoolkit.errors import InvalidUrlError
from mediatoolkit.validation import is_valid_url, validate_url


@pytest.mark.parametrize("url", [
    "https://www.youtube.com/watch?v=abc",
    "http://example.com",
    "  https://soundcloud.com/a/b  ",
    "HTTPS://Example.com/x",
    "http://localhost:8080/v",
    "https://[::1]/x",
])
def test_valid(url):
    assert validate_url(url) == url.strip()


@pytest.mark.parametrize("url", [
    "", "   ", "youtube.com/watch", "ftp://example.com/a", "file:///C:/x.mp4",
    "javascript:alert(1)", "http://", "https:///path", "http://exa mple.com",
    "https://example.com/a\nb", "http://a:99999", "http://[::1", "https://.com",
    "https://a..b/x", "x" * 3000,
])
def test_invalid(url):
    with pytest.raises(InvalidUrlError):
        validate_url(url)
    assert not is_valid_url(url)
