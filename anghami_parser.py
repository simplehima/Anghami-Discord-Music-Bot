"""Resolve Anghami links (song / playlist) to a list of (title, artist, album).

play.anghami.com is a JS single-page app, so the HTML has no song data any more
(the old regex scraper returned nothing). The web app reads its data from the
public JSON endpoints below, which need no login for songs and playlists.
"""
import re

import requests

API = "https://coussa.anghami.com/rest/v1"
HEADERS = {"User-Agent": "Mozilla/5.0"}
TIMEOUT = 15

_LINK = re.compile(
    r"anghami\.com/(?:[a-z]{2}/)?(?P<kind>song|playlist)/(?P<id>\d+)", re.I
)


def is_anghami_url(text: str) -> bool:
    return "anghami." in text.lower() and "http" in text.lower()


def _get(endpoint: str, **params) -> dict:
    params["output"] = "jsonhp"
    r = requests.get(f"{API}/{endpoint}", params=params, headers=HEADERS, timeout=TIMEOUT)
    r.raise_for_status()
    data = r.json()
    if data.get("status") != "ok":
        msg = (data.get("error") or {}).get("message") or data.get("message") or "unknown error"
        raise ValueError(msg)
    return data


def _walk_songs(node, out):
    """Collect every dict that looks like a song (has title + artist)."""
    if isinstance(node, dict):
        if node.get("title") and node.get("artist") and node.get("id"):
            out.append(node)
            return
        for v in node.values():
            _walk_songs(v, out)
    elif isinstance(node, list):
        for v in node:
            _walk_songs(v, out)


def extract_song_info(url: str):
    """Return list of (title, artist, album). Raises ValueError on bad link."""
    # follow short links (anghami.page.link etc.)
    m = _LINK.search(url)
    if not m:
        r = requests.get(url, headers=HEADERS, timeout=TIMEOUT, allow_redirects=True)
        m = _LINK.search(r.url)
    if not m:
        raise ValueError("Only Anghami song and playlist links are supported.")

    kind, ident = m.group("kind").lower(), m.group("id")

    if kind == "song":
        s = _get("GETsong.view", songid=ident)
        return [(s["title"], s.get("artist", ""), s.get("album", ""))]

    data = _get("GETplaylist.view", playlistid=ident)
    songs = []
    _walk_songs(data.get("sections", []), songs)
    seen, result = set(), []
    for s in songs:
        if s["id"] in seen:
            continue
        seen.add(s["id"])
        result.append((s["title"], s.get("artist", ""), s.get("album", "")))
    return result
