"""Media filter presets: local-only, duration, age and tag.

Covers both the grid (/media) and the shuffle deck (/api/media/shuffle), since a
preset that narrows the grid but not the deck would silently play everything.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from unittest.mock import Mock

from fastapi.testclient import TestClient

import app.scanner as scanner
from app import stats as stats_mod
from app.main import app
from app.models import Link


def _link(session, url, title="t", local_file="", duration=0, tags="", age_days=0):
    when = datetime.now() - timedelta(days=age_days)
    link = Link(url=url, post_title=title, post_permalink="", status="sent",
                sent_at=when, found_at=when, local_file=local_file,
                duration=duration, tags=tags)
    session.add(link)
    session.commit()
    return link.id


def _seed(session):
    _link(session, "https://v.redd.it/a/x.mp4", "local clip",
          local_file="Main/x.mp4", duration=200, tags="amateur, couple", age_days=1)
    _link(session, "https://i.redd.it/b.jpg", "remote pic", duration=0,
          tags="solo", age_days=30)
    _link(session, "https://v.redd.it/c/y.mp4", "old local clip",
          local_file="Main/y.mp4", duration=20, tags="couple", age_days=90)


def test_local_preset_only_returns_file_backed(fresh_db):
    session = fresh_db.get_session()
    try:
        _seed(session)
    finally:
        session.close()
    with TestClient(app) as client:
        html = client.get("/media", params={"local": 1}).text
    assert "local clip" in html and "old local clip" in html
    assert "remote pic" not in html


def test_min_duration_preset(fresh_db):
    session = fresh_db.get_session()
    try:
        _seed(session)
    finally:
        session.close()
    with TestClient(app) as client:
        html = client.get("/media", params={"min_dur": 60}).text
    assert "local clip" in html
    assert "old local clip" not in html


def test_age_preset(fresh_db):
    session = fresh_db.get_session()
    try:
        _seed(session)
    finally:
        session.close()
    with TestClient(app) as client:
        html = client.get("/media", params={"days": 7}).text
    assert "local clip" in html
    assert "old local clip" not in html and "remote pic" not in html


def test_tag_preset(fresh_db):
    session = fresh_db.get_session()
    try:
        _seed(session)
    finally:
        session.close()
    with TestClient(app) as client:
        html = client.get("/media", params={"tag": "couple"}).text
    assert "local clip" in html and "old local clip" in html
    assert "remote pic" not in html


def test_shuffle_deck_honours_presets(fresh_db):
    session = fresh_db.get_session()
    try:
        ids = [ _link(session, "https://v.redd.it/a/x.mp4", local_file="Main/x.mp4",
                      duration=200, tags="couple", age_days=1),
                _link(session, "https://i.redd.it/b.jpg", duration=0, tags="solo",
                      age_days=30) ]
    finally:
        session.close()
    with TestClient(app) as client:
        body = client.get("/api/media/shuffle", params={"local": 1}).json()
        assert body["ids"] == [ids[0]]
        body = client.get("/api/media/shuffle", params={"tag": "solo"}).json()
        assert body["ids"] == [ids[1]]


def test_preset_chips_render(fresh_db):
    with TestClient(app) as client:
        html = client.get("/media").text
    for label in ("Everything", "Local only", "Favorites", "Last 7 days"):
        assert label in html
    assert 'href="/media?local=1"' in html
    assert 'href="/media?min_dur=180"' in html
    # the default view marks "Everything" active
    assert 'class="chip on"' in html


def test_pagination_keeps_presets(fresh_db):
    session = fresh_db.get_session()
    try:
        for n in range(60):
            _link(session, f"https://v.redd.it/p{n}/x.mp4", f"clip {n}",
                  local_file=f"Main/{n}.mp4", duration=100)
    finally:
        session.close()
    with TestClient(app) as client:
        html = client.get("/media", params={"local": 1}).text
    assert "Showing 1" in html
    assert "local=1" in html and "page=2" in html


# --- redgifs metadata: tags + duration feed the tag and length filters --------
def test_redgifs_lookup_reports_tags_and_duration(monkeypatch):
    monkeypatch.setattr(scanner, "_rg_token", "tok")
    resp = Mock()
    resp.status_code = 200
    resp.json.return_value = {"gif": {"userName": "u", "tags": ["a", "b"],
                                      "duration": 42.5}}
    monkeypatch.setattr(scanner.requests, "get", lambda *a, **k: resp)

    alive, _size, creator, details = scanner._check_url_alive(
        "https://www.redgifs.com/watch/Abc")
    assert alive is True and creator == "u"
    assert details["tags"] == ["a", "b"]
    assert details["duration"] == 42.5


def test_link_check_stores_tags_and_duration(fresh_db, monkeypatch):
    session = fresh_db.get_session()
    when = datetime.now()
    link = Link(url="https://www.redgifs.com/watch/Abc", post_title="t",
                post_permalink="", status="sent", sent_at=when, found_at=when)
    session.add(link)
    session.commit()
    link_id = link.id
    session.close()

    monkeypatch.setattr(scanner, "_check_url_alive",
                        lambda url: (True, None, "creator1",
                                     {"tags": ["Amateur", "Teen"],
                                      "views": 5, "likes": 2, "duration": 61}))
    monkeypatch.setattr(scanner.time, "sleep", lambda s: None)
    assert scanner.run_link_check() is True

    session = fresh_db.get_session()
    try:
        row = session.query(Link).filter(Link.id == link_id).one()
        assert row.tags == "Amateur, Teen"
        assert row.duration == 61
        assert row.creator == "creator1"
    finally:
        session.close()


# --- top tag chips + clickable poster/subreddit in the player ----------------
def test_top_tags_counts_and_folds_case(fresh_db):
    session = fresh_db.get_session()
    try:
        _link(session, "https://v.redd.it/a/x.mp4", tags="Amateur, Teen")
        _link(session, "https://v.redd.it/b/x.mp4", tags="amateur, Solo")
        _link(session, "https://v.redd.it/c/x.mp4", tags="Solo")
    finally:
        session.close()

    stats_mod._TAG_CACHE.update(at=0.0, rows=[])
    session = fresh_db.get_session()
    try:
        counts = dict(stats_mod.top_tags(session, limit=10))
    finally:
        session.close()
    assert counts["Amateur"] == 2
    assert counts["Solo"] == 2
    assert counts["Teen"] == 1


def test_tag_chips_render_with_counts(fresh_db):
    session = fresh_db.get_session()
    try:
        _link(session, "https://v.redd.it/a/x.mp4", tags="Amateur, Teen")
        _link(session, "https://v.redd.it/b/x.mp4", tags="Amateur")
    finally:
        session.close()

    stats_mod._TAG_CACHE.update(at=0.0, rows=[])
    with TestClient(app) as client:
        html = client.get("/media").text
    assert "tagchips" in html
    assert 'href="/media?tag=Amateur"' in html
    assert "tagn" in html


def test_player_links_poster_subreddit_and_tags(fresh_db):
    session = fresh_db.get_session()
    when = datetime.now()
    try:
        session.add(Link(url="https://v.redd.it/a/x.mp4", post_title="t",
                         post_permalink="", status="sent", sent_at=when,
                         found_at=when, author="someposter", subreddit="somesub",
                         tags="Amateur, Teen"))
        session.commit()
    finally:
        session.close()

    with TestClient(app) as client:
        html = client.get("/media").text
    # the player renders the poster, subreddit and each tag as filter links
    assert "function metaBits" in html and "function tagBits" in html
    assert "/media?author=" in html and "/media?subreddit=" in html
    assert "/media?tag=" in html
