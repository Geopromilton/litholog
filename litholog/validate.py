"""Data checks that catch the usual borehole-data mistakes before anything is drawn or estimated."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from .project import Project

TOL = 1e-6


@dataclass
class Issue:
    level: str  # "error", "warning" or "info"
    borehole: str
    message: str

    def __str__(self):
        return f"[{self.level.upper():7}] {self.borehole or '-':>10}: {self.message}"


def validate(project: Project) -> list[Issue]:
    issues: list[Issue] = []
    add = lambda lvl, bh, msg: issues.append(Issue(lvl, bh, msg))  # noqa: E731

    for note in getattr(project, "notes", []):
        add("info", "", note)
    _collars(project, add)
    for bh in project:
        td = bh.total_depth
        if pd.isna(td):
            add("warning", bh.id, "No total depth given; using the deepest logged depth")
        _lithology(project, bh, td, add)

        for _, r in bh.construction.iterrows():
            f, t = r["from"], r["to"]
            if pd.isna(f) or pd.isna(t) or t <= f:
                add("error", bh.id, f"construction '{r['element']}' has invalid From/To ({_fmt(f)}-{_fmt(t)})")
            elif pd.notna(td) and t > td + TOL:
                add("warning", bh.id, f"construction '{r['element']}' extends below total depth")

        for _, r in bh.water_levels.iterrows():
            if pd.isna(r["depth"]):
                add("error", bh.id, "water level with no depth value")
            elif pd.notna(td) and r["depth"] > td:
                add("warning", bh.id, f"water level {_fmt(r['depth'])} m is below total depth")
        wl = bh.water_levels.dropna(subset=["depth"])
        if len(wl) > 1 and wl["date"].isna().any():
            add("warning", bh.id, "some water levels have no readable date, so the latest one may be wrong")

        dh = bh.downhole
        if len(dh) and (dh["depth"].isna().any() or dh["value"].isna().any()):
            add("warning", bh.id, "some downhole rows have missing depth/value and are skipped")
        if len(dh) and pd.notna(td) and dh["depth"].max() > td + TOL:
            add("warning", bh.id, f"downhole readings go to {_fmt(dh['depth'].max())} m, below total depth")

        _intervals(bh, bh.assays, "assay", td, add)
        for c in project.grade_columns if len(bh.assays) else ():
            low = pd.to_numeric(bh.assays[c], errors="coerce") < 0
            if low.any():
                add("error", bh.id, f"assays: {int(low.sum())} negative value(s) in '{c}' (missing-value codes such "
                                    "as -99 must be blank)")
        _intervals(bh, bh.geotech, "geotech", td, add)
        for col, hi in (("rqd", 100), ("recovery", 100), ("spt_n", 200)):
            v = bh.geotech[col].dropna() if len(bh.geotech) else pd.Series(dtype=float)
            if ((v < 0) | (v > hi)).any():
                add("error", bh.id, f"geotech: {col.upper().replace('_', ' ')} outside 0-{hi}")
        _survey(bh, td, add)
        fr = bh.fractures
        if len(fr):
            if ((fr["dip"] < 0) | (fr["dip"] > 90)).any():
                add("error", bh.id, "fractures: dip outside 0-90 degrees")
            if ((fr["dip_direction"] < 0) | (fr["dip_direction"] > 360)).any():
                add("error", bh.id, "fractures: dip direction outside 0-360 degrees")

    if len(project.water_quality):
        from .hydrochem import charge_balance_error

        wq = project.water_quality
        for bid, e in zip(wq["borehole_id"], charge_balance_error(wq)):
            if np.isnan(e):
                add("warning", bid, "water sample: a major ion (Ca, Mg, Na, HCO3, Cl or SO4) is missing")
            elif abs(e) > 10:
                add("error", bid, f"water sample: ion balance error {e:+.1f} % (limit 5 %)")
            elif abs(e) > 5:
                add("warning", bid, f"water sample: ion balance error {e:+.1f} % (limit 5 %)")
    return issues


def _collars(project, add):
    b = project.boreholes
    ids = b["borehole_id"]
    for bid in ids[ids.duplicated()].unique():
        add("error", bid, "Borehole ID appears more than once in the Boreholes sheet")
    for bid, x, y, z in zip(ids, b["x"], b["y"], b["elevation"]):
        if pd.isna(x) or pd.isna(y):
            add("warning", bid, "No X/Y coordinates (needed for sections and maps)")
        if pd.isna(z) and b["elevation"].notna().any():
            add("warning", bid, "No ground elevation (taken from the DEM or the neighbouring holes in 3D models)")
    xy = b.dropna(subset=["x", "y"])
    same = xy[xy.duplicated(subset=["x", "y"], keep=False)]
    for (_, _), g in same.groupby(["x", "y"]):
        add("warning", g["borehole_id"].iloc[0], f"Same coordinates as {', '.join(g['borehole_id'].iloc[1:])}")
    if len(xy) >= 5:  # a mistyped digit puts one hole far from the rest
        for c, name in (("x", "X"), ("y", "Y")):
            med = xy[c].median()
            mad = max((xy[c] - med).abs().median(), 1.0)
            for bid, v in zip(xy["borehole_id"], xy[c]):
                if abs(v - med) > 50 * mad:
                    add("error", bid, f"{name} = {v:g} is far from the other boreholes (check for a wrong digit)")


def _lithology(project, bh, td, add):
    lith = bh.lithology
    if lith.empty:
        add("warning", bh.id, "No lithology intervals")
    prev_to = 0.0
    for _, r in lith.iterrows():
        f, t = r["from"], r["to"]
        where = f"lithology {_fmt(f)}-{_fmt(t)} m"
        if pd.isna(f) or pd.isna(t):
            add("error", bh.id, f"{where}: From/To is missing or not a number")
            continue
        if f < 0:
            add("error", bh.id, f"{where}: negative depth")
        if t <= f:
            add("error", bh.id, f"{where}: To must be deeper than From")
        if f < prev_to - TOL:
            add("error", bh.id, f"{where}: overlaps the interval above (which ends at {_fmt(prev_to)} m)")
        elif f > prev_to + TOL:
            add("warning", bh.id, f"Gap in lithology between {_fmt(prev_to)} and {_fmt(f)} m")
        if not r["code"]:
            add("error", bh.id, f"{where}: lithology code is empty")
        elif r["code"] not in project.legend:
            add("warning", bh.id, f"{where}: code '{r['code']}' is not in the legend (drawn grey)")
        prev_to = max(prev_to, t)
    if len(lith) and pd.notna(td):
        if prev_to > td + TOL:
            add("warning", bh.id, f"Lithology goes to {_fmt(prev_to)} m, deeper than total depth {_fmt(td)} m")
        elif prev_to < td - TOL:
            add("warning", bh.id, f"Lithology ends at {_fmt(prev_to)} m but total depth is {_fmt(td)} m")


def _intervals(bh, df, what, td, add):
    """Overlaps, reversed intervals and depths beyond the hole, for interval tables that may have gaps."""
    prev = -np.inf
    for f, t in zip(df["from"], df["to"]):
        if pd.isna(f) or pd.isna(t) or t < f or (t == f and what == "assay"):
            add("error", bh.id, f"{what} interval {_fmt(f)}-{_fmt(t)} m is not valid")
            continue
        if f < prev - TOL:
            add("error", bh.id, f"{what} interval {_fmt(f)}-{_fmt(t)} m overlaps the one above")
        prev = max(prev, t)
    if len(df) and pd.notna(td) and prev > td + TOL:
        add("warning", bh.id, f"{what} intervals go to {_fmt(prev)} m, deeper than total depth {_fmt(td)} m")


def _survey(bh, td, add):
    s = bh.survey
    if not len(s):
        return
    if s["depth"].duplicated().any():
        add("error", bh.id, "survey: the same depth appears twice")
    if ((s["dip"] < -90) | (s["dip"] > 90)).any():
        add("error", bh.id, "survey: dip outside -90 to 90 degrees")
    elif (s["dip"] > 0).any():
        add("warning", bh.id, "survey: a positive dip means the hole points upwards")
    if ((s["azimuth"] < 0) | (s["azimuth"] > 360)).any():
        add("error", bh.id, "survey: azimuth outside 0-360 degrees")
    if s["azimuth"].isna().any() and (s["dip"] > -89.5).any():
        add("warning", bh.id, "survey: an inclined station has no azimuth (north is assumed)")
    if pd.notna(td) and s["depth"].max() > td + TOL:
        add("warning", bh.id, f"survey goes to {_fmt(s['depth'].max())} m, below total depth")
    g = s.dropna(subset=["depth", "dip"]).sort_values("depth")
    if len(g) > 1:  # drill rods do not bend this fast
        d, dip = np.diff(g["depth"]), np.abs(np.diff(g["dip"]))
        with np.errstate(divide="ignore", invalid="ignore"):
            bend = np.where(d > 0, dip / d * 30, 0)
        if bend.max() > 15:
            add("warning", bh.id, f"survey: dip changes {bend.max():.0f} degrees in 30 m (check the readings)")


def _fmt(v) -> str:
    return "?" if pd.isna(v) else f"{v:g}"
