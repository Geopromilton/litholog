"""LAS (Log ASCII Standard) 2.0 / 3.0 reader for wireline logs.

Reads the curves (gamma, resistivity, SP, density ...) and converts them into LithoLog's
downhole table. Depths in feet are converted to metres.
"""

from __future__ import annotations

import re
from pathlib import Path

import numpy as np
import pandas as pd

FEET = 0.3048
DEPTH_NAMES = ("DEPT", "DEPTH", "MD", "TDEP", "BDEP")


class LasFile:
    """Parsed LAS file. ``data`` holds one column per curve, as in the file."""

    def __init__(self, well_info: dict, curves: list[dict], data: pd.DataFrame):
        self.well = well_info
        self.curves = curves
        self.data = data

    @property
    def well_name(self) -> str:
        for k in ("WELL", "UWI", "API"):
            if self.well.get(k):
                return self.well[k]
        return "Unknown"

    @property
    def depth_curve(self) -> dict:
        return next((c for c in self.curves if c["name"].upper() in DEPTH_NAMES), self.curves[0])

    @property
    def curve_names(self) -> list[str]:
        """Curves other than depth."""
        d = self.depth_curve["name"]
        return [c["name"] for c in self.curves if c["name"] != d]

    @property
    def depth_in_feet(self) -> bool:
        return self.depth_curve.get("unit", "").strip().upper() in ("F", "FT", "FEET", "FOOT")

    @property
    def depths(self) -> pd.Series:
        """Depths in metres."""
        d = self.data[self.depth_curve["name"]]
        return d * FEET if self.depth_in_feet else d

    def to_downhole_table(self, borehole_id: str | None = None) -> pd.DataFrame:
        """Long table: borehole_id, depth (m), parameter, value, unit."""
        bid = borehole_id or self.well_name
        depth = self.depths
        rows = []
        for c in self.curves:
            if c["name"] == self.depth_curve["name"]:
                continue
            v = self.data[c["name"]]
            ok = v.notna() & np.isfinite(v) & depth.notna()
            rows.append(pd.DataFrame({"borehole_id": bid, "depth": depth[ok].round(4), "parameter": c["name"],
                                      "value": v[ok], "unit": c.get("unit", "")}))
        if not rows:
            return pd.DataFrame(columns=["borehole_id", "depth", "parameter", "value", "unit"])
        return pd.concat(rows, ignore_index=True)


def _header_line(s: str):
    """MNEM.UNIT  value : description -> (mnemonic, unit, value, description)."""
    m = re.match(r"^([^.]*?)\s*\.(\S*)(.*)$", s)
    if not m:
        return None
    body = m.group(3)
    value, _, desc = body.rpartition(":") if ":" in body else (body, "", "")
    return m.group(1).strip(), m.group(2).strip(), value.strip(), desc.strip()


def read_las(path: Path | str) -> LasFile:
    """Read a LAS file."""
    p = Path(path)
    text = p.read_text(encoding="utf-8", errors="replace")
    well: dict[str, str] = {}
    curves: list[dict] = []
    section, data_lines, delimiter = "", [], None
    for line in text.splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        if s.startswith("~"):
            name = s[1:].upper()
            # LAS 3.0 names its sections in full (~Log_Definition, ~Log_Data)
            section = ("A" if name.startswith(("A", "LOG_DATA", "ASCII")) else
                       "C" if name.startswith(("C", "LOG_DEFINITION")) else name[:1])
            continue
        if section == "A":
            data_lines.append(s)
            continue
        h = _header_line(s)
        if not h:
            continue
        mnem, unit, value, desc = h
        if section == "V" and mnem.upper() == "DLM":
            delimiter = {"COMMA": ",", "TAB": "\t"}.get(value.upper())
        elif section == "W":
            # Some LAS 1.2 files put the value after the colon
            well[mnem.upper()] = value or desc
        elif section == "C" and mnem:
            taken = {c["name"] for c in curves}
            name, n = mnem, 2
            while name in taken:
                name, n = f"{mnem}_{n}", n + 1
            curves.append({"name": name, "unit": unit, "desc": desc})
    if not curves:
        raise ValueError(f"{p.name}: no ~C (curve) section found in the LAS file")

    try:
        null = float(well.get("NULL", -999.25))
    except ValueError:
        null = -999.25
    sep = delimiter or ("," if data_lines and "," in data_lines[0] else None)
    values = []
    for s in data_lines:
        for tok in s.split(sep) if sep else s.split():
            try:
                values.append(float(tok))
            except ValueError:
                values.append(np.nan)
    n = len(curves)
    arr = np.array(values[: len(values) // n * n], float).reshape(-1, n)
    df = pd.DataFrame(arr, columns=[c["name"] for c in curves])
    df = df.mask(np.isclose(df, null))
    return LasFile(well, curves, df)
