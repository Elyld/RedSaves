"""The /media page's inline scripts must actually parse as JavaScript.

A single unescaped apostrophe inside a single-quoted JS string terminates the
literal, which kills the whole <script> block: MEDIA and openLb never get
defined, and every card click silently does nothing while the page still looks
fine. Node is the only real parser available here, so skip when it is absent.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import tempfile

import pytest
from fastapi.testclient import TestClient

from app.main import app

SCRIPT_RE = re.compile(r"<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>", re.S)


def test_media_page_inline_scripts_parse(fresh_db):
    if shutil.which("node") is None:
        pytest.skip("node is not installed")

    with TestClient(app) as client:
        html = client.get("/media").text

    blocks = SCRIPT_RE.findall(html)
    assert blocks, "no inline scripts found on /media"

    with tempfile.TemporaryDirectory() as tmp:
        for i, block in enumerate(blocks):
            path = f"{tmp}/block{i}.js"
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(block)
            result = subprocess.run(["node", "--check", path],
                                    capture_output=True, text=True)
            assert result.returncode == 0, (
                f"/media inline script {i} does not parse as JavaScript:\n"
                f"{result.stderr[:800]}")


def test_media_page_has_no_bare_apostrophe_notes(fresh_db):
    """The specific regression: a Python-escaped \\' that reached JS unescaped."""
    with TestClient(app) as client:
        html = client.get("/media").text

    assert "this one isn't downloaded" not in html
