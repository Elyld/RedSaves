"""Sending every batch to two JDownloader instances (Unraid + home PC).

The second instance is optional. When one instance is down the links must still
count as sent, otherwise the next scan re-sends them to the instance that
already downloaded them.
"""

from __future__ import annotations

from dataclasses import replace
from unittest.mock import Mock

import app.scanner as scanner


def _device():
    linkgrabber = Mock()
    linkgrabber.query_packages.return_value = []
    device = Mock()
    device.linkgrabber = linkgrabber
    return device


def _fake_multi_jd(monkeypatch, devices):
    api = Mock()
    api.get_device.side_effect = lambda name: devices.get(name)
    monkeypatch.setattr(scanner, "Myjdapi", Mock(return_value=api))
    return api


def test_single_target_without_second_device(config):
    assert config.jd_targets() == [("dev", "/dl")]


def test_second_target_uses_its_own_folder(config):
    cfg = replace(config, device_name_2="JDownloader@joshm",
                  destination_folder_2="RedSaves")
    assert cfg.jd_targets() == [("dev", "/dl"), ("JDownloader@joshm", "RedSaves")]


def test_second_target_falls_back_to_primary_folder(config):
    cfg = replace(config, device_name_2="pc")
    assert cfg.jd_targets() == [("dev", "/dl"), ("pc", "/dl")]


def test_batch_reaches_both_devices(fresh_db, monkeypatch, config):
    unraid, pc = _device(), _device()
    _fake_multi_jd(monkeypatch, {"dev": unraid, "pc": pc})
    cfg = replace(config, device_name_2="pc", destination_folder_2="RedSaves")

    assert scanner.send_to_jdownloader(cfg, ["https://i.imgur.com/a.gif"]) == 1

    unraid.linkgrabber.add_links.assert_called_once()
    pc.linkgrabber.add_links.assert_called_once()
    assert unraid.linkgrabber.add_links.call_args[0][0][0]["destinationFolder"] == "/dl"
    assert pc.linkgrabber.add_links.call_args[0][0][0]["destinationFolder"] == "RedSaves"
    assert pc.linkgrabber.add_links.call_args[0][0][0]["links"] == "https://i.imgur.com/a.gif"


def test_one_dead_device_still_counts_as_sent(fresh_db, monkeypatch, config):
    unraid = _device()
    unraid.linkgrabber.add_links.side_effect = RuntimeError("pc offline")
    pc = _device()
    _fake_multi_jd(monkeypatch, {"dev": unraid, "pc": pc})
    cfg = replace(config, device_name_2="pc")

    assert scanner.send_to_jdownloader(cfg, ["https://i.imgur.com/a.gif"]) == 1
    pc.linkgrabber.add_links.assert_called_once()


def test_missing_second_device_does_not_block_the_first(fresh_db, monkeypatch, config):
    unraid = _device()
    _fake_multi_jd(monkeypatch, {"dev": unraid, "pc": None})
    cfg = replace(config, device_name_2="pc")

    assert scanner.send_to_jdownloader(cfg, ["https://i.imgur.com/a.gif"]) == 1
    unraid.linkgrabber.add_links.assert_called_once()


def test_both_devices_failing_marks_nothing_sent(fresh_db, monkeypatch, config):
    a, b = _device(), _device()
    a.linkgrabber.add_links.side_effect = RuntimeError("boom")
    b.linkgrabber.add_links.side_effect = RuntimeError("boom")
    _fake_multi_jd(monkeypatch, {"dev": a, "pc": b})
    cfg = replace(config, device_name_2="pc")

    assert scanner.send_to_jdownloader(cfg, ["https://i.imgur.com/a.gif"]) == 0


def test_from_env_reads_the_second_device(monkeypatch):
    env = {
        "EMAIL": "a@b.c", "PASSWORD": "pw", "DEVICE_NAME": "Unraid",
        "CLIENT_ID": "cid", "SECRET_TOKEN": "sec", "REFRESH_TOKEN": "ref",
        "REDDIT_USERNAME": "u", "DESTINATION_FOLDER": "RedSaves",
        "PUSHOVER_USER_KEY": "puk", "PUSHOVER_API_TOKEN": "pat",
        "DEVICE_NAME_2": "JDownloader@joshm", "DESTINATION_FOLDER_2": "RedSaves",
    }
    for key, value in env.items():
        monkeypatch.setenv(key, value)

    cfg = scanner.ScanConfig.from_env()
    assert cfg is not None
    assert cfg.jd_targets() == [("Unraid", "RedSaves"),
                                ("JDownloader@joshm", "RedSaves")]
