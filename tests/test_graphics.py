"""The choice between the graphics driver and the software renderer, without needing Windows."""

import pytest

from litholog.studio import graphics as g


@pytest.fixture
def windows(monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr(g.sys, "platform", "win32")
    monkeypatch.setattr(g, "_software_library", lambda: tmp_path / "opengl32.dll")
    monkeypatch.setattr(g.subprocess, "call", lambda cmd: calls.append(cmd) or 7)
    return calls


def test_good_driver_changes_nothing(windows, monkeypatch):
    for v in ((4, 6), (3, 2), None):
        monkeypatch.setattr(g, "driver_version", lambda v=v: v)
        assert g.prepare(["a.xlsx"]) is None
    assert windows == []


def test_old_driver_starts_again_with_software(windows, monkeypatch):
    monkeypatch.setattr(g, "driver_version", lambda: (1, 1))
    assert g.prepare(["a.xlsx"]) == 7
    assert windows[0][1:] == ["-m", "litholog.studio", "a.xlsx", g.FLAG]
    monkeypatch.setattr(g, "_software_library", lambda: None)      # nothing to fall back on: try anyway
    assert g.prepare(["a.xlsx"]) is None


def test_other_systems_are_left_alone():
    assert g.driver_version() is None or g.sys.platform == "win32"
