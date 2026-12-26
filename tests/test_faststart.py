"""The faststart pass must flip the box order and never touch a good file."""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile

import pytest

from app import faststart


def _make_mp4(path: str, streamable: bool) -> None:
    cmd = [faststart.ffmpeg_bin(), "-v", "error", "-y",
           "-f", "lavfi", "-i", "testsrc=duration=1:size=64x48:rate=10",
           "-c:v", "mpeg4", "-f", "mp4"]
    if streamable:
        cmd += ["-movflags", "+faststart"]
    cmd.append(path)
    subprocess.run([str(c) for c in cmd], check=True, capture_output=True, timeout=120)


pytestmark = pytest.mark.skipif(not faststart.available(),
                                reason="ffmpeg is not installed")


def test_tail_indexed_file_is_detected_and_remuxed(tmp_path):
    src = str(tmp_path / "tail.mp4")
    _make_mp4(src, streamable=False)
    assert faststart.is_faststart(src) is False
    assert faststart.box_order(src).index("moov") > faststart.box_order(src).index("mdat")

    payload = faststart.mdat_size(src)
    assert payload > 0

    changed, note = faststart.remux(src)
    assert changed is True, note
    assert faststart.is_faststart(src) is True
    assert os.path.getsize(src) > 0
    assert faststart.mdat_size(src) == payload   # byte-identical media data


def test_faststart_file_is_left_alone(tmp_path):
    src = str(tmp_path / "good.mp4")
    _make_mp4(src, streamable=True)
    assert faststart.is_faststart(src) is True

    before = os.stat(src).st_mtime_ns
    changed, note = faststart.remux(src)
    assert (changed, note) == (False, "already faststart")
    assert os.stat(src).st_mtime_ns == before


def test_backup_dir_keeps_the_original(tmp_path, monkeypatch):
    src = str(tmp_path / "media" / "clip.mp4")
    os.makedirs(os.path.dirname(src))
    _make_mp4(src, streamable=False)
    backup = str(tmp_path / "backup")
    monkeypatch.setenv("FASTSTART_BACKUP_DIR", backup)

    changed, note = faststart.remux(src)
    assert changed is True, note
    kept = os.path.join(backup, "clip.mp4")
    assert os.path.exists(kept)
    assert faststart.is_faststart(kept) is False          # the original
    assert faststart.is_faststart(src) is True            # the new one


def test_non_mp4_is_rejected(tmp_path):
    junk = tmp_path / "notes.mp4"
    junk.write_text("not an mp4 at all")
    assert faststart.is_faststart(str(junk)) is None
    assert faststart.remux(str(junk)) == (False, "not a plain mp4")
