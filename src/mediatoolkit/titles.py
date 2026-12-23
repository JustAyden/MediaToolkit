"""Turn video titles into song names: ``Artist - Song (Official Audio)`` becomes ``Song``."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional

# Words that only describe the upload, not the song. A bracket group or a trailing
# "- Official Audio" part is dropped only if EVERY word in it is one of these, so
# "(feat. X)", "(Remix)", "(Live)" or "(Acoustic)" always survive.
_NOISE_WORDS = frozenset({
    "official", "music", "video", "audio", "lyric", "lyrics", "lyrical", "visualizer",
    "visualiser", "hd", "hq", "4k", "8k", "1080p", "720p", "full", "song", "with",
    "clip", "mv", "m", "v",
})
# A trailing "- something" part is only dropped if it also contains one of these, so a real song
# called "Video" or "Song" is never removed by mistake. (Inside brackets, weak words are fine.)
_STRONG_WORDS = frozenset({
    "official", "lyric", "lyrics", "lyrical", "visualizer", "visualiser", "mv", "hd", "hq",
    "4k", "8k", "1080p", "720p",
})
_QUALITY_WORDS = frozenset({"4k", "8k", "hd", "hq", "1080p", "720p"})
_REMASTER_WORDS = frozenset({"remaster", "remastered"})

_BRACKETS = re.compile(r"\s*[\(\[\{\u3010\u300c]([^\)\]\}\u3011\u300d]*)[\)\]\}\u3011\u300d]")
_ANY_SEPARATOR = re.compile(r"\s+[-\u2013\u2014|]\s+")
_DASH = re.compile(r"\s+[-\u2013\u2014]\s+")


@dataclass(frozen=True)
class SongNames:
    artist: Optional[str]
    title: str


def _is_noise(text: str, *, strong_required: bool = False) -> bool:
    tokens = re.findall(r"[a-z0-9]+", text.lower())
    if not tokens or not all(t in _NOISE_WORDS or t in _REMASTER_WORDS for t in tokens):
        return False
    if strong_required and not any(t in _STRONG_WORDS for t in tokens):
        return False
    # "Remastered" alone is part of the song's name; "4K Remaster" is video quality talk.
    return not (any(t in _REMASTER_WORDS for t in tokens) and not any(t in _QUALITY_WORDS for t in tokens))


def _tidy(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip(" \t-\u2013\u2014|:")


def strip_noise(title: str) -> str:
    """Remove ``(Official Audio)``-style groups and ``- Official Video`` tails."""
    text = _BRACKETS.sub(lambda m: "" if _is_noise(m.group(1)) else m.group(0), title)
    text = _tidy(text)
    while True:
        matches = list(_ANY_SEPARATOR.finditer(text))
        if matches and _is_noise(text[matches[-1].end():], strong_required=True):
            text = _tidy(text[:matches[-1].start()])
            continue
        return text


def _norm(name: str) -> str:
    """Compare artist names loosely: case, spaces, punctuation, VEVO/Topic suffixes ignored."""
    text = re.sub(r"\s*-\s*topic$", "", name.lower().strip())
    text = re.sub(r"[\W_]+", "", text)
    return re.sub(r"vevo$", "", text)


def song_names(title: str, track: Optional[str] = None, artist: Optional[str] = None) -> SongNames:
    """Best artist and song title for tagging and file names.

    A site-provided ``track`` is trusted. Otherwise a leading ``Artist - `` is removed when it
    matches the known artist; unrelated ``X - Y`` titles are left alone, because guessing could
    mangle titles that are not songs.
    """
    if track:
        return SongNames(artist, strip_noise(track) or _tidy(track))
    cleaned = strip_noise(title)
    match = _DASH.search(cleaned)
    if match and artist:
        left, right = cleaned[:match.start()], cleaned[match.end():]
        na, nl = _norm(artist), _norm(left)
        if len(na) >= 2 and len(nl) >= 2 and right and (na == nl or na in nl or nl in na):
            channel_like = na != _norm(artist.lower().replace("vevo", "")) or artist.lower().endswith("vevo")
            keep_artist = na == nl and not channel_like
            return SongNames(artist if keep_artist else left, right)
    return SongNames(artist, cleaned or _tidy(title) or title)
