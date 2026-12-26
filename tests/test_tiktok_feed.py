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


def test_feed_double_tap_stars_and_hold_is_2x(fresh_db):
    html = _media_html()
    # double tap stars only (never un-stars), cancels the pending pause
    assert "shufStarBurst" in html
    assert "if (!it.fav) toggleFav(id)" in html
    assert "clearTimeout(shufTapTimer)" in html
    # long-press: 2x while held, back to 1x on release
    assert "v.playbackRate = 2" in html
    assert "v.playbackRate = 1" in html
    assert 'id="shuf-rate"' in html
    # single tap pause/resume survives, delayed so double tap can win
    assert "}, 280);" in html


def test_feed_progress_bar_seeks(fresh_db):
    html = _media_html()
    assert 'id="shuf-progress"' in html
    assert 'id="shuf-progress-fill"' in html
    # tap/drag scrubbing sets currentTime from the pointer position
    assert "v.currentTime = ratio * v.duration" in html
    assert "setPointerCapture" in html
    assert "shufScrubbing" in html
    css = CSS.read_text(encoding="utf-8")
    assert ".shuf-progress" in css
    assert "touch-action: none" in css


def test_feed_swipe_right_more_like_this(fresh_db):
    html = _media_html()
    assert "shufMoreLikeThis" in html
    # reuses the existing shuffle endpoint filtered by author/subreddit,
    # inserts next in the deck, no new write path
    assert "'/api/media/shuffle?' + key + '='" in html
    assert "shufInsertNext" in html
    # horizontal gesture must not fight native vertical scroll-snap
    css = CSS.read_text(encoding="utf-8")
    assert "touch-action: pan-y" in css


def test_feed_ambient_blur_backdrop(fresh_db):
    html = _media_html()
    assert "shufBackdrop" in html
    assert "shuf-bg" in html
    assert "shufSyncBackdrop" in html
    css = CSS.read_text(encoding="utf-8")
    assert "filter: blur(28px)" in css


def test_item_api_carries_thumbnail_for_backdrop(fresh_db):
    from app.database import get_session
    from app.models import Link

    session = get_session()
    link = Link(url="https://www.reddit.com/r/x/comments/1/t/",
                author="poster", subreddit="x",
                thumbnail="https://example.com/t.jpg")
    session.add(link)
    session.commit()
    lid = link.id
    session.close()
    with TestClient(app) as client:
        body = client.get(f"/api/media/item/{lid}").json()
    assert body["thumbnail"] == "https://example.com/t.jpg"
    assert body["author"] == "poster" and body["sub"] == "x"


def test_feed_item_fetch_failures_not_cached_or_blank_forever(fresh_db):
    html = _media_html()
    # non-OK responses reject instead of caching a 404 body as an item
    assert "if (!r.ok) throw new Error" in html
    # render failure resets the flag so a later activation retries
    assert html.count("delete slide.dataset.rendered") >= 1
    assert "Could not load this item" in html
    # open-original never points at "undefined"
    assert "it.url || '#'" in html


def test_feed_prunes_old_slides_and_preloads_metadata_ahead(fresh_db):
    html = _media_html()
    # deck/DOM stay bounded: slides >100 behind are pruned, count offset kept
    assert "shufPrune" in html
    assert "shufDeck.splice(0, removed)" in html
    assert "shufPruned + shufPos" in html
    # only the current slide preloads the whole file
    assert "v.preload = pos === shufPos ? 'auto' : 'metadata'" in html


def test_feed_untitled_fallback_and_title_clamp(fresh_db):
    html = _media_html()
    # raw-URL titles are replaced with a short sub/author/Untitled fallback
    assert "'Untitled'" in html
    css = CSS.read_text(encoding="utf-8")
    assert "-webkit-line-clamp: 2" in css


def test_readme_notes_redgifs_feed_limits():
    readme = (CSS.parent.parent.parent.parent / "README.md").read_text(
        encoding="utf-8")
    assert "redgifs iframe slides have no embed" in readme


def test_feed_reopen_starts_on_first_slide(fresh_db):
    html = _media_html()
    # scroll reset must happen after unhiding, or it is a no-op and the
    # feed reopens one slide down
    assert html.index("box.hidden = false;") < html.index("feed.scrollTop = 0;")
    assert html.count("feed.scrollTop = 0;") == 1


def test_feed_more_like_this_capped_and_skips_deleted(fresh_db):
    html = _media_html()
    assert "if (collected.length >= 8) return;" in html
    assert "'[deleted]'" in html


def test_feed_progress_bar_clears_action_buttons():
    css = CSS.read_text(encoding="utf-8")
    # meta bottom padding (2.4rem = 38px) clears the 24px progress hit area
    assert "padding-bottom: calc(2.4rem" in css
    assert "height: 24px; cursor: pointer" in css


def test_feed_backdrop_never_downloads_video_twice(fresh_db):
    html = _media_html()
    # no second <video> element for the backdrop, and nothing plays it
    assert '<video class="shuf-bg"' not in html
    assert "bg.play()" not in html
    # thumbnail image or a canvas painted from the main element instead
    assert '<canvas class="shuf-bg"' in html
    assert "drawImage(v, 0, 0" in html


def test_feed_prune_before_far_jump_scroll(fresh_db):
    html = _media_html()
    go = html[html.index("function shufGo(pos)"):]
    go = go[:go.index("function shufOpen()")]
    assert go.index("shufPrune(pos, false)") < go.index("scrollIntoView")
    assert "adjustScroll !== false" in html


def test_feed_zen_mode_hides_chrome(fresh_db):
    html = _media_html()
    # entry button in the chrome, discreet exit button left in zen
    assert 'id="shuf-zen"' in html
    assert 'id="shuf-zen-exit"' in html
    assert "function shufSetZen(on)" in html
    # keyboard: Z toggles, Escape leaves zen before it closes the feed
    assert "shufSetZen(!shufZen)" in html
    assert "if (shufZen) shufSetZen(false); else shufClose();" in html
    # session-only: reset off on both open and close, never persisted
    assert html.count("shufSetZen(false);") >= 3
    assert "localStorage" not in html.split("shufSetZen")[1].split("}")[0]
    css = CSS.read_text(encoding="utf-8")
    # meta, progress, and toast all go; backdrop and gestures stay
    assert ".shuf.zen .shuf-meta" in css
    assert ".shuf.zen .shuf-progress" in css
    assert ".shuf.zen .shuf-toast" in css
    assert ".shuf-zen-exit" in css
