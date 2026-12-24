"""The shuffle player is a TikTok-style vertical feed.

One item fills the screen; swipe (native scroll-snap) or mouse wheel
advances. There is no next/prev button. These tests pin the markup, the
gesture handlers, and the render-window behaviour so a later edit cannot
quietly turn it back into a button deck or render the whole 1000+ item
deck at once.
"""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app

CSS = (Path(__file__).resolve().parent.parent
       / "app" / "static" / "css" / "style.css")


def _media_html() -> str:
    with TestClient(app) as client:
        return client.get("/media").text


def test_feed_markup_has_no_next_or_prev_button(fresh_db):
    html = _media_html()
    assert 'id="shuf-feed"' in html
    assert 'id="shuf-next"' not in html
    assert 'id="shuf-prev"' not in html
    # star, open-original, and close survive the recode
    assert 'id="shuf-fav"' in html
    assert 'id="shuf-open"' in html
    assert 'id="shuf-close"' in html


def test_feed_gesture_handlers_present(fresh_db):
    html = _media_html()
    # swipe comes from scroll-snap; wheel is one slide per gesture
    assert "addEventListener('wheel'" in html
    assert "shufWheelLock" in html
    # activation (play current, pause others) is observer-driven
    assert "IntersectionObserver" in html
    # keyboard stays as an extra, both axes
    assert "ArrowDown" in html and "ArrowUp" in html
    # video end auto-advances; loop must be off or ended never fires
    assert "v.onended" in html
    assert "v.loop = false" in html


def test_feed_renders_only_a_window(fresh_db):
    html = _media_html()
    # slides are built empty and filled near the current position only
    assert "shufRenderSlide(pos + d)" in html
    assert "delete s.dataset.rendered" in html
    # reaching the end appends a reshuffled deck instead of stopping
    assert "shufExtend" in html


def test_feed_css_is_scroll_snap_fullscreen():
    css = CSS.read_text(encoding="utf-8")
    assert "scroll-snap-type: y mandatory" in css
    assert "scroll-snap-stop: always" in css
    assert ".shuf-slide" in css
    # an iframe (redgifs) must not swallow the swipe meant for the feed
    assert ".shuf-slide iframe { pointer-events: none; }" in css
    # no leftover merge-conflict marker at the end of the file
    assert ">>>>>>>" not in css
