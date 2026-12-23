import pytest

from mediatoolkit.titles import SongNames, song_names, strip_noise


@pytest.mark.parametrize("raw,expected", [
    ("Juice WRLD - K Like A Russian (Official Audio)", "Juice WRLD - K Like A Russian"),
    ("Song [Official Music Video]", "Song"),
    ("Song (Official Video) (4K Remaster)", "Song"),
    ("Song | Official Audio", "Song"),
    ("Artist - Song - Official Lyric Video", "Artist - Song"),
    ("\u3010MV\u3011Song", "Song"),
    ("Song (Lyrics) [HD]", "Song"),
    # parts of the real title must survive
    ("Song (feat. Someone)", "Song (feat. Someone)"),
    ("Song (Remix)", "Song (Remix)"),
    ("Song (Live at Wembley)", "Song (Live at Wembley)"),
    ("Song (Remastered 2011)", "Song (Remastered 2011)"),
    ("Song (Remastered)", "Song (Remastered)"),
    ("Video Games", "Video Games"),
    ("Official Secrets", "Official Secrets"),
    ("Audio Bullys - Shot Down", "Audio Bullys - Shot Down"),
    ("Artist - Video", "Artist - Video"),
    ("Artist - Song", "Artist - Song"),
    ("Artist - Full Song", "Artist - Full Song"),
])
def test_strip_noise(raw, expected):
    assert strip_noise(raw) == expected


@pytest.mark.parametrize("title,track,artist,exp_artist,exp_title", [
    ("Juice WRLD - K Like A Russian (Official Audio)", None, "Juice WRLD", "Juice WRLD", "K Like A Russian"),
    ("Juice WRLD \u2013 K Like A Russian (Official Audio)", None, "Juice WRLD", "Juice WRLD", "K Like A Russian"),
    ("juice wrld - Song", None, "Juice WRLD", "Juice WRLD", "Song"),
    ("Juice WRLD & Marshmello - Come & Go (Official Video)", None, "Juice WRLD", "Juice WRLD & Marshmello", "Come & Go"),
    ("Juice WRLD - Lucid Dreams (Official Music Video)", None, "JuiceWRLDVEVO", "Juice WRLD", "Lucid Dreams"),
    ("Rick Astley - Never Gonna Give You Up (Official Video) (4K Remaster)", None, "Rick Astley", "Rick Astley", "Never Gonna Give You Up"),
    ("Artist - Song - Official Audio", None, "Artist", "Artist", "Song"),
    # site-provided track names are trusted
    ("Whatever (Official Video)", "Clean Track", "Real Artist", "Real Artist", "Clean Track"),
    # unrelated "X - Y" titles are not guessed at
    ("Joe Rogan Experience #123 - Elon Musk", None, "PowerfulJRE", "PowerfulJRE", "Joe Rogan Experience #123 - Elon Musk"),
    ("Dune - Part Two Trailer", None, None, None, "Dune - Part Two Trailer"),
    ("Just A Title", None, "Someone", "Someone", "Just A Title"),
    ("Juice WRLD - ", None, "Juice WRLD", "Juice WRLD", "Juice WRLD"),
])
def test_song_names(title, track, artist, exp_artist, exp_title):
    assert song_names(title, track, artist) == SongNames(exp_artist, exp_title)


def test_never_returns_an_empty_title():
    assert song_names("(Official Video)").title == "(Official Video)"
    assert song_names("   ").title
