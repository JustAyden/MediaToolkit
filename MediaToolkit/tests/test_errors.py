import errno

from mediatoolkit.errors import describe_exception


class DownloadError(Exception):
    pass


class GeoRestrictedError(DownloadError):
    pass


def test_ytdlp_messages():
    assert "geo" in describe_exception(DownloadError("ERROR: not available in your country")).lower()
    assert "unavailable" in describe_exception(DownloadError("ERROR: Video unavailable"))
    assert "private" in describe_exception(DownloadError("ERROR: Private video. Sign in"))
    assert "not supported" in describe_exception(DownloadError("ERROR: Unsupported URL: x"))
    assert "network" in describe_exception(DownloadError("Unable to download webpage: timed out")).lower()
    assert "No matching format" in describe_exception(DownloadError("Requested format is not available"))
    assert "yt-dlp" in describe_exception(DownloadError("weird"))


def test_os_errors():
    assert "full" in describe_exception(OSError(errno.ENOSPC, "No space")).lower()
    assert "Permission" in describe_exception(PermissionError("x"))
    assert "network" in describe_exception(ConnectionResetError()).lower()
