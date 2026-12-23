"""The logo files of the Windows program and its installer."""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
PACK = ROOT / "packaging"
Image = pytest.importorskip("PIL.Image")


def test_icon_has_every_size_and_fills_it():
    ico = Image.open(PACK / "litholog.ico")
    assert {(s, s) for s in (16, 20, 24, 32, 40, 48, 64, 128, 256)} <= ico.info["sizes"]
    for s in (16, 32, 48, 256):
        box = ico.ico.getimage((s, s)).convert("RGBA").getchannel("A").point(lambda a: 255 * (a > 100)).getbbox()
        assert box[3] - box[1] >= 0.9 * s, (s, box)          # the old mark filled two thirds of the square


def test_installer_finds_its_files():
    text = (PACK / "litholog.iss").read_text(encoding="utf-8")
    names = re.findall(r"packaging\\([\w.]+)", text.split("[Setup]")[1])
    assert "litholog.ico" in names
    for n in names + ["../LICENSE", "../docs/LithoLog_Studio_User_Manual.pdf"]:
        assert (PACK / n).exists(), n
    assert 'icon="packaging/litholog.ico"' in (ROOT / "LithoLogStudio.spec").read_text(encoding="utf-8")
