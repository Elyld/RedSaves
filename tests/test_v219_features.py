"""v2.19.0 — resend links JDownloader never delivered, without losing the
library filenames.

JDownloader's redgifs crawler answers "Host problem?" and then keeps the link
dead (linkcrawlerretry can only answer ERROR_FILE_NOT_FOUND), so RedSaves now
hands it the direct mp4 and renames the link in the LinkGrabber to the name the
plugin would have produced: ``<YYYY-MM-DD>_<creator> - <slug>.mp4``.
"""

from __future__ import annotations

from datetime import datetime
from unittest.mock import Mock

import app.scanner as scanner
from app.models import Link

GIF = {
    "id": "smoggyrepulsiveorangutan",
    "userName": "sofiamellon",
    "createDate": 1797444440,          # 2026-12-16 UTC
    "urls": {"hd": "https://media.redgifs.com/SmoggyRepulsiveOrangutan.mp4"},
}


def _live(monkeypatch, gif=None):
    gif = gif or GIF
    def fake(slug):
        return True, None, gif["userName"], {
            "tags": [], "views": 1, "likes": 1, "duration": 12.0,
            "direct": gif["urls"]["hd"], "filename": scanner._rg_canonical_name(gif),
            "slug": gif["id"],
        }
    monkeypatch.setattr(scanner, "_redgifs_lookup", fake)


def _dead(monkeypatch):
    monkeypatch.setattr(scanner, "_redgifs_lookup",
                        lambda slug: (False, None, None, {}))


# --- the filename JDownloader would have used -------------------------------
def test_canonical_name_matches_the_plugins_scheme():
    assert scanner._rg_canonical_name(GIF) == (
        "2026-12-16_sofiamellon - smoggyrepulsiveorangutan.mp4")


def test_canonical_name_without_a_creator_or_date():
    assert scanner._rg_canonical_name({"id": "abc"}) == "abc.mp4"
    assert scanner._rg_canonical_name({"id": "abc", "userName": "u"}) == "u - abc.mp4"


def test_canonical_name_needs_a_slug():
    assert scanner._rg_canonical_name({"userName": "u"}) == ""


# --- what gets pushed -------------------------------------------------------
def test_live_redgifs_link_is_pushed_as_the_direct_mp4(monkeypatch):
    _live(monkeypatch)
    entries = scanner.jd_push_entries(["https://www.redgifs.com/watch/smoggyrepulsiveorangutan"])
    assert entries == [(
        "https://www.redgifs.com/watch/smoggyrepulsiveorangutan",
        "https://media.redgifs.com/SmoggyRepulsiveOrangutan.mp4",
        "2026-12-16_sofiamellon - smoggyrepulsiveorangutan.mp4",
    )]


def test_dead_redgifs_link_falls_back_to_the_watch_page(monkeypatch):
    _dead(monkeypatch)
    entries = scanner.jd_push_entries(["https://redgifs.com/watch/evendetailedgilamonster"])
    assert entries == [("https://redgifs.com/watch/evendetailedgilamonster",
                        "https://redgifs.com/watch/evendetailedgilamonster", None)]


def test_api_hiccup_still_pushes_the_watch_page(monkeypatch):
    monkeypatch.setattr(scanner, "_redgifs_lookup", lambda slug: (None, None, None, {}))
    _orig, push, name = scanner.jd_push_entries(["https://www.redgifs.com/watch/x"])[0]
    assert push == "https://www.redgifs.com/watch/x" and name is None


def test_deleted_gif_is_reported_dead(monkeypatch):
    """redgifs answers 410 Gone for a deleted gif, not 404."""
    monkeypatch.setattr(scanner, "_rg_token", "tok")
    resp = Mock()
    resp.status_code = 410
    monkeypatch.setattr(scanner.requests, "get", lambda *a, **k: resp)
    alive, _size, _creator, details = scanner._redgifs_lookup("gone")
    assert alive is False and details == {}


def test_other_hosts_keep_the_old_rewrite(monkeypatch):
    _live(monkeypatch)
    entries = scanner.jd_push_entries(["https://v.redd.it/abc", "https://i.redd.it/x.jpg"])
    assert entries == [
        ("https://v.redd.it/abc", "https://v.redd.it/abc/HLSPlaylist.m3u8", None),
        ("https://i.redd.it/x.jpg", "https://i.redd.it/x.jpg", None),
    ]


def test_known_filename_is_reused_instead_of_a_lookup(monkeypatch):
    _dead(monkeypatch)
    entries = scanner.jd_push_entries(
        ["https://www.redgifs.com/watch/x"],
        name_for=lambda url: "2020-01-01_u - x.mp4")
    assert entries[0][2] == "2020-01-01_u - x.mp4"


# --- renaming in the LinkGrabber --------------------------------------------
class FakeDownloads:
    def query_links(self):
        return []


class FakeGrabber:
    def __init__(self, links, move_after=None, visible_after_add=False):
        self.links = links
        self.renamed = {}
        self.added = None
        self.calls = 0
        self.move_after = move_after
        self.visible_after_add = visible_after_add

    def add_links(self, *a, **k):
        self.added = (a[0] if a else k.get("links"))[0]
        return {"id": 1}

    def query_links(self):
        self.calls += 1
        if self.visible_after_add and self.added is None:
            return []           # nothing crawled yet
        if self.move_after is not None and self.calls > self.move_after:
            return []           # JDownloader moved them to the download list
        return self.links

    def rename_link(self, uuid, name):
        self.renamed[uuid] = name

    def query_packages(self):
        return []

    def move_to_downloadlist(self, *a, **k):
        return True


def _dev(grabber):
    device = Mock()
    device.linkgrabber = grabber
    device.downloads = FakeDownloads()
    device.linkchecker = None
    return device


def test_rename_grabbed_sets_the_library_name():
    grab = FakeGrabber([{"uuid": "u1", "url": "https://media.redgifs.com/A.mp4"}])
    renamed = scanner._rename_grabbed(_dev(grab), {"https://media.redgifs.com/A.mp4":
                                                   "2026-12-16_u - a.mp4"}, delay=0)
    assert renamed == 1
    assert grab.renamed == {"u1": "2026-12-16_u - a.mp4"}


def test_rename_grabbed_reports_links_that_already_left():
    grab = FakeGrabber([], move_after=0)
    assert scanner._rename_grabbed(_dev(grab), {"https://x/A.mp4": "a.mp4"},
                                   attempts=2, delay=0) == 0


def test_send_renames_redgifs_links_before_moving_them(fresh_db, monkeypatch, config):
    _live(monkeypatch)
    grab = FakeGrabber([{"uuid": "u1",
                         "url": "https://media.redgifs.com/SmoggyRepulsiveOrangutan.mp4"}],
                       visible_after_add=True)
    device = _dev(grab)
    api = Mock()
    api.get_device.return_value = device
    monkeypatch.setattr(scanner, "Myjdapi", Mock(return_value=api))
    spy = Mock(wraps=scanner._rename_grabbed)
    monkeypatch.setattr(scanner, "_rename_grabbed", spy)

    scanner.send_to_jdownloader(config, ["https://www.redgifs.com/watch/smoggyrepulsiveorangutan"])

    assert grab.added["links"] == "https://media.redgifs.com/SmoggyRepulsiveOrangutan.mp4"
    assert spy.called
    assert grab.renamed == {"u1": "2026-12-16_sofiamellon - smoggyrepulsiveorangutan.mp4"}


# --- who gets re-sent -------------------------------------------------------
def _row(session, url, local_file="", alive=True, checked=True, jd_status=""):
    row = Link(url=url, local_file=local_file, alive=alive,
               checked_at=datetime(2026, 12, 31) if checked else None,
               jd_status=jd_status, status="sent")
    session.add(row)
    session.commit()
    return row


def test_candidates_need_a_file_missing_and_a_verified_live_link(fresh_db):
    session = fresh_db.get_session()
    try:
        _row(session, "https://www.redgifs.com/watch/missing")
        _row(session, "https://www.redgifs.com/watch/have", local_file="Main/a.mp4")
        _row(session, "https://www.redgifs.com/watch/dead", alive=False)
        _row(session, "https://www.redgifs.com/watch/unchecked", checked=False)
        got = [u for _i, u in scanner._repush_candidates(session, {})]
    finally:
        session.close()
    assert got == ["https://www.redgifs.com/watch/missing"]


def test_candidates_skip_links_jdownloader_is_already_working_on(fresh_db):
    session = fresh_db.get_session()
    try:
        _row(session, "https://www.redgifs.com/watch/a")
        _row(session, "https://www.redgifs.com/watch/b")
        _row(session, "https://www.redgifs.com/watch/c")
        _row(session, "https://www.redgifs.com/watch/d")
        jd_state = {
            "https://www.redgifs.com/watch/a": "queued",
            "https://www.redgifs.com/watch/b": "downloading",
            "https://www.redgifs.com/watch/c": "done",
            "https://media.redgifs.com/D.mp4": "done",   # matched by slug
        }
        got = [u for _i, u in scanner._repush_candidates(session, jd_state)]
    finally:
        session.close()
    assert got == []


def test_local_file_predicate_covers_an_empty_but_present_path(fresh_db):
    session = fresh_db.get_session()
    try:
        row = _row(session, "https://www.redgifs.com/watch/missing")
        assert row.local_file == ""
        assert len(scanner._repush_candidates(session, {})) == 1
    finally:
        session.close()


# --- end-to-end repush ------------------------------------------------------
def test_repush_sends_the_missing_batch_and_remembers_the_filename(fresh_db, monkeypatch, config):
    _live(monkeypatch)
    grab = FakeGrabber([{"uuid": "u1",
                         "url": "https://media.redgifs.com/SmoggyRepulsiveOrangutan.mp4"}],
                       visible_after_add=True)
    device = _dev(grab)
    api = Mock()
    api.get_device.return_value = device
    monkeypatch.setattr(scanner, "Myjdapi", Mock(return_value=api))

    session = fresh_db.get_session()
    try:
        _row(session, "https://www.redgifs.com/watch/smoggyrepulsiveorangutan")
    finally:
        session.close()

    assert scanner.run_repush_missing(config) is True

    assert grab.added["links"] == "https://media.redgifs.com/SmoggyRepulsiveOrangutan.mp4"
    session = fresh_db.get_session()
    try:
        row = session.query(Link).first()
        assert row.jd_filename == (
            "2026-12-16_sofiamellon - smoggyrepulsiveorangutan.mp4")
        assert row.sent_at is not None
    finally:
        session.close()
    progress = scanner.get_repush_progress()
    assert progress["running"] is False
    assert progress["sent"] == 1


def test_repush_says_nothing_missing_when_everything_is_local(fresh_db, monkeypatch, config):
    api = Mock()
    api.get_device.return_value = _dev(FakeGrabber([]))
    monkeypatch.setattr(scanner, "Myjdapi", Mock(return_value=api))
    session = fresh_db.get_session()
    try:
        _row(session, "https://www.redgifs.com/watch/have", local_file="Main/a.mp4")
    finally:
        session.close()

    scanner.run_repush_missing(config)
    assert scanner.get_repush_progress()["note"] == "nothing missing"


def test_repush_without_credentials_is_a_no_op(monkeypatch):
    _live(monkeypatch)
    monkeypatch.setattr(scanner.ScanConfig, "from_env", staticmethod(lambda: None))
    scanner.run_repush_missing(None)
    progress = scanner.get_repush_progress()
    assert progress["running"] is False
    assert "credentials" in progress["note"]


def test_repush_does_not_run_twice(fresh_db, monkeypatch, config):
    assert scanner._repush_lock.acquire(blocking=False)
    try:
        assert scanner.run_repush_missing(config) is False
    finally:
        scanner._repush_lock.release()


# --- the UI has to offer it -------------------------------------------------
def test_media_page_offers_the_resend_button(fresh_db):
    from fastapi.testclient import TestClient
    from app.main import app

    _row(fresh_db.get_session(), "https://www.redgifs.com/watch/x")
    with TestClient(app) as client:
        page = client.get("/media").text
        status = client.get("/api/repush-status").json()
    assert 'action="/media/resend-missing"' in page
    assert "Resend missing" in page
    assert status["running"] is False and "candidates" in status


def test_resend_endpoint_refuses_a_second_run(fresh_db):
    from fastapi.testclient import TestClient
    from app.main import app

    assert scanner._repush_lock.acquire(blocking=False)
    try:
        with TestClient(app) as client:
            assert client.post("/media/resend-missing").status_code == 409
    finally:
        scanner._repush_lock.release()


def test_repush_job_is_scheduled(fresh_db, monkeypatch):
    from app import scheduler

    class FakeSched:
        def __init__(self):
            self.jobs = {}

        def get_job(self, job_id):
            return self.jobs.get(job_id)

        def remove_job(self, job_id):
            self.jobs.pop(job_id, None)

        def add_job(self, fn, trigger, id=None, **kw):
            self.jobs[id] = fn

    fake = FakeSched()
    monkeypatch.setattr(scheduler, "scheduler", fake)
    monkeypatch.setattr(scheduler, "_parse_time", lambda raw, default: (0, 0))
    scheduler.schedule_from_settings()
    assert scheduler.REPUSH_JOB_ID in fake.jobs


# --- numeric-slug redgifs URLs ---------------------------------------------
# redgifs migrated old posts to word slugs: /watch/861625276655198089 resolves
# to AggravatingReliableAquaticleech.mp4. Nothing in the stored URL resembles
# the file, so the known filename is the only thing that can match it — and
# without that the nightly resend would re-download it forever.
NUMERIC_URL = "https://www.redgifs.com/watch/861625276655198089"
NUMERIC_NAME = "2025-11-26_rmhardco - aggravatingreliableaquaticleech.mp4"


def test_link_keys_add_the_word_slug():
    assert scanner._link_keys(NUMERIC_URL) == ["861625276655198089"]
    assert scanner._link_keys(NUMERIC_URL, NUMERIC_NAME) == [
        "861625276655198089",
        "2025-11-26_rmhardco - aggravatingreliableaquaticleech",
    ]


def test_match_local_finds_a_numeric_slug_by_its_known_filename(tmp_path):
    landed = tmp_path / NUMERIC_NAME
    landed.write_bytes(b"x" * 100)
    indexed = scanner._indexed_media(tmp_path)

    assert scanner._match_local(scanner._link_keys(NUMERIC_URL), indexed)[0] is None
    assert scanner._match_local(scanner._link_keys(NUMERIC_URL, NUMERIC_NAME),
                                indexed)[0] == landed


def test_filescan_matches_a_numeric_slug_link(fresh_db, tmp_path, monkeypatch):
    media = tmp_path / "media"
    media.mkdir()
    (media / NUMERIC_NAME).write_bytes(b"x" * 100)
    monkeypatch.setenv("MEDIA_DIR", str(media))

    session = fresh_db.get_session()
    try:
        row = _row(session, NUMERIC_URL)
        row.jd_filename = NUMERIC_NAME
        session.commit()
    finally:
        session.close()

    scanner.run_filescan()

    session = fresh_db.get_session()
    try:
        assert session.query(Link).first().local_file == NUMERIC_NAME
    finally:
        session.close()


def test_candidates_skip_a_link_whose_file_already_landed(fresh_db, tmp_path):
    media = tmp_path / "media"
    media.mkdir()
    (media / NUMERIC_NAME).write_bytes(b"x" * 100)
    session = fresh_db.get_session()
    try:
        row = _row(session, NUMERIC_URL)
        row.jd_filename = NUMERIC_NAME
        session.commit()
        got = scanner._repush_candidates(session, {}, scanner._indexed_media(media))
    finally:
        session.close()
    assert got == []
