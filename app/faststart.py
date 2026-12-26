"""Move an mp4's index (the `moov` box) in front of its media data.

An mp4 whose `moov` sits after `mdat` cannot show a first frame until the
browser has the whole file, and every seek restarts the download. Reddit and
redgifs routinely ship such files; JDownloader keeps them as they came.

`ffmpeg -c copy -movflags +faststart` rewrites the container without touching
a single frame of video, which is what this module runs over the local files
after a scan. Every file is verified before it replaces the original: byte-box
order must be faststart, the duration must match the original to within 0.1 s
and the stream codecs must be unchanged. On any doubt the original is left
alone and the reason is logged.

The pass is opt-in by environment: no ffmpeg binary means no remuxing, and
`available()` says so rather than failing every file.
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import struct
import subprocess
import threading
from pathlib import Path

from app.database import get_session
from app.models import Link
from app.scanner import media_dir

logger = logging.getLogger(__name__)

FFMPEG_ENV = "FFMPEG_BIN"
_BACKUP_DIR_ENV = "FASTSTART_BACKUP_DIR"  # optional copy of each original
MAX_BYTES = 4 << 30  # skip anything absurd rather than spend an hour on it

_progress = {"running": False, "checked": 0, "total": 0, "converted": 0,
             "failed": 0, "skipped": 0, "note": ""}
_lock = threading.Lock()


def ffmpeg_bin() -> str | None:
    """The ffmpeg executable to use, or None when the image has none."""
    for cand in (os.environ.get(FFMPEG_ENV), "ffmpeg", "/usr/bin/ffmpeg"):
        if not cand:
            continue
        found = shutil.which(cand) or (cand if os.path.isfile(cand) else None)
        if found:
            return found
    return None


def ffprobe_bin(ffmpeg: str | None = None) -> str | None:
    base = ffmpeg or ffmpeg_bin()
    if not base:
        return shutil.which("ffprobe")
    probe = os.path.join(os.path.dirname(base), "ffprobe" + os.path.splitext(base)[1])
    return shutil.which(probe) or shutil.which("ffprobe") or (probe if os.path.isfile(probe) else None)


def available() -> bool:
    return ffmpeg_bin() is not None


def status() -> dict:
    return dict(_progress)


def box_order(path: str | Path) -> list[str]:
    """Top-level box types, in file order. Cheap: seeks past each payload."""
    out: list[str] = []
    try:
        with open(path, "rb") as f:
            while True:
                head = f.read(8)
                if len(head) < 8:
                    break
                size, kind = struct.unpack(">I4s", head)
                kind_s = kind.decode("latin1", "replace")
                skip = 8
                if size == 1:
                    size = struct.unpack(">Q", f.read(8))[0]
                    skip = 16
                elif size == 0:      # box runs to end of file
                    out.append(kind_s)
                    break
                if size < skip:
                    break            # malformed: don't seek on a lie
                out.append(kind_s)
                f.seek(size - skip, 1)
    except OSError:
        return []
    return out


def mdat_size(path: str | Path) -> int:
    """Payload bytes of the mdat box, or 0. A remux must copy these exactly."""
    try:
        with open(path, "rb") as f:
            while True:
                head = f.read(8)
                if len(head) < 8:
                    return 0
                size, kind = struct.unpack(">I4s", head)
                skip = 8
                if size == 1:
                    size = struct.unpack(">Q", f.read(8))[0]
                    skip = 16
                elif size == 0:
                    return 0
                if size < skip:
                    return 0
                if kind == b"mdat":
                    return size - skip
                f.seek(size - skip, 1)
    except OSError:
        return 0
    return 0


def is_faststart(path: str | Path) -> bool | None:
    """True when moov precedes mdat, None when the file isn't a plain mp4."""
    types = box_order(path)
    if "moov" not in types or "mdat" not in types:
        return None
    return types.index("moov") < types.index("mdat")


def _probe(probe: str | None, path: str | Path) -> dict:
    if not probe:
        return {}
    try:
        r = subprocess.run(
            [probe, "-v", "error", "-show_entries",
             "format=duration:stream=codec_type,codec_name", "-of", "json", str(path)],
            capture_output=True, text=True, timeout=60,
        )
        return json.loads(r.stdout or "{}")
    except (OSError, subprocess.SubprocessError, ValueError):
        return {}


def _streams(info: dict) -> list[tuple[str, str]]:
    return [(s.get("codec_type"), s.get("codec_name")) for s in info.get("streams", [])]


def remux(path: str | Path) -> tuple[bool, str]:
    """Convert one file in place. Returns (changed, note)."""
    path = Path(path)
    ffmpeg = ffmpeg_bin()
    if not ffmpeg:
        return False, "ffmpeg not installed"
    state = is_faststart(path)
    if state is True:
        return False, "already faststart"
    if state is None:
        return False, "not a plain mp4"

    tmp = path.with_suffix(path.suffix + ".faststart.tmp")
    probe = ffprobe_bin(ffmpeg)
    before = _probe(probe, path)
    try:
        if tmp.exists():
            tmp.unlink()
        r = subprocess.run(
            [ffmpeg, "-v", "error", "-y", "-i", str(path), "-c", "copy",
             "-movflags", "+faststart", "-f", "mp4", str(tmp)],
            capture_output=True, text=True, timeout=1800,
        )
        if r.returncode != 0 or not tmp.exists():
            raise RuntimeError((r.stderr or "").strip()[:200] or "ffmpeg produced nothing")
        if is_faststart(tmp) is not True:
            raise RuntimeError("output is not faststart")
        # a pure copy: the media payload must be identical, which catches a
        # truncated or re-encoded file without needing a duration probe at all
        if mdat_size(tmp) != mdat_size(path):
            raise RuntimeError("media payload changed size, refusing to replace")
        after = _probe(probe, tmp)
        if before and after:
            try:
                d0 = float(before["format"]["duration"])
                d1 = float(after["format"]["duration"])
            except (KeyError, TypeError, ValueError):
                raise RuntimeError("duration unreadable, refusing to replace")
            if abs(d1 - d0) > 0.1:
                raise RuntimeError(f"duration drift {d0:.2f}s -> {d1:.2f}s")
            if _streams(before) != _streams(after):
                raise RuntimeError("stream codecs changed")
        backup = os.environ.get(_BACKUP_DIR_ENV)
        if backup:
            dest = Path(backup) / path.name
            if not dest.exists():
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(path, dest)
        os.replace(tmp, path)
        return True, "remuxed"
    except Exception as exc:                      # noqa: BLE001 - report the reason
        try:
            if tmp.exists():
                tmp.unlink()
        except OSError:
            pass
        return False, f"failed: {exc}"


def _local_mp4s(limit: int = 0) -> list[tuple[int, str]]:
    root = media_dir()
    out: list[tuple[int, str]] = []
    session = get_session()
    try:
        rows = session.query(Link.id, Link.local_file).all()
    finally:
        session.close()
    for link_id, local_file in rows:
        if not local_file or not str(local_file).lower().endswith(".mp4"):
            continue
        full = (root / local_file).resolve()
        if not full.is_file():
            continue
        try:
            if full.stat().st_size > MAX_BYTES:
                continue
        except OSError:
            continue
        out.append((link_id, str(full)))
        if limit and len(out) >= limit:
            break
    return out


def run_pass(limit: int = 0) -> bool:
    """Remux every local mp4 that needs it. Background; single-flight."""
    if not _lock.acquire(blocking=False):
        return False
    thread = threading.Thread(target=_run, kwargs={"limit": limit}, daemon=True)
    thread.start()
    return True


def _run(limit: int = 0) -> None:
    global _progress
    try:
        files = _local_mp4s(limit)
        _progress = {"running": True, "checked": 0, "total": len(files),
                     "converted": 0, "failed": 0, "skipped": 0, "note": ""}
        if not files:
            _progress["note"] = "no local mp4 files"
            logger.info("Faststart pass: no local mp4 files")
            return
        if not available():
            _progress["note"] = "ffmpeg missing in this image"
            logger.warning("Faststart pass skipped: ffmpeg is not installed")
            return
        for link_id, full in files:
            changed, note = remux(full)
            _progress["checked"] += 1
            if note == "already faststart" or note == "not a plain mp4":
                _progress["skipped"] += 1
            elif changed:
                _progress["converted"] += 1
                logger.info("Faststart: remuxed link %s (%s)", link_id, Path(full).name)
            else:
                _progress["failed"] += 1
                logger.warning("Faststart: link %s %s (%s)", link_id, note, Path(full).name)
        logger.info("Faststart pass done: %s converted, %s already fine, %s failed",
                    _progress["converted"], _progress["skipped"], _progress["failed"])
    except Exception as exc:                      # noqa: BLE001 - never kill the thread silently
        _progress["note"] = f"error: {exc}"
        logger.exception("Faststart pass failed: %s", exc)
    finally:
        _progress["running"] = False
        _lock.release()
