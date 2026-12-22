"""Read AGS4 ground-investigation files (.ags), the exchange format most geotechnical contractors deliver.

Groups read: LOCA (collars), GEOL (strata), ISPT (standard penetration tests), CORE (recovery and RQD),
WSTG (water strikes), ABBR (names of the legend codes) and PROJ (project name). Every other group in the
file is left out and named in ``project.notes``, so nothing is dropped silently.
"""

from __future__ import annotations

import csv
from pathlib import Path

import numpy as np
import pandas as pd

from .project import TABLE_COLUMNS, Project, empty_table

READ = ("LOCA", "GEOL", "ISPT", "CORE", "WSTG", "ABBR", "PROJ")
HOUSEKEEPING = ("TRAN", "TYPE", "UNIT", "DICT")
SPT_DRIVE = 0.45   # m: seating drive plus the two test drives


def looks_like_ags(path) -> bool:
    try:
        with open(path, encoding="utf-8-sig", errors="replace") as f:
            return any(line.strip().upper().startswith('"GROUP"') for _, line in zip(range(20), f))
    except OSError:
        return False


def read_groups(path) -> dict[str, pd.DataFrame]:
    """Every group of an AGS4 file as a table of text; units are in ``table.attrs['units']``."""
    raw = Path(path).read_bytes()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp1252", errors="replace")
    heads, units, rows, group = {}, {}, {}, None
    for n, row in enumerate(csv.reader(text.splitlines()), 1):
        if not row or not "".join(row).strip():
            continue
        tag, cells = row[0].strip().upper(), [c.strip() for c in row[1:]]
        if tag == "GROUP":
            group = cells[0].upper() if cells else None
            rows.setdefault(group, [])
        elif group is None:
            raise ValueError(f"{Path(path).name}: line {n} comes before the first GROUP, so this is not an AGS4 file")
        elif tag == "HEADING":
            heads[group] = [c.upper() for c in cells]
        elif tag == "UNIT":
            units[group] = cells
        elif tag == "DATA":
            if group not in heads:
                raise ValueError(f"{Path(path).name}: line {n} has data for {group} before its HEADING line")
            w = len(heads[group])
            rows[group].append((cells + [""] * w)[:w])
    out = {}
    for g, h in heads.items():
        out[g] = pd.DataFrame(rows[g], columns=h)
        out[g].attrs["units"] = dict(zip(h, units.get(g, [])))
    return out


def load_ags(path, name: str | None = None) -> Project:
    path = Path(path)
    groups = read_groups(path)
    if "LOCA" not in groups or "LOCA_ID" not in groups["LOCA"]:
        raise ValueError(f"{path.name}: no LOCA group with borehole positions (only AGS4 files are supported, not AGS3)")
    notes: list[str] = []

    def text(g, col):
        t = groups[g]
        return t[col].str.strip() if col in t else pd.Series([""] * len(t), index=t.index)

    def num(g, col):
        s = text(g, col)
        v = pd.to_numeric(s.replace("", np.nan), errors="coerce")
        bad = int((v.isna() & (s != "")).sum())
        if bad:
            notes.append(f"{g}: {bad} {col} value(s) are not numbers and were left blank.")
        return v

    loca = pd.DataFrame({"borehole_id": text("LOCA", "LOCA_ID"), "x": num("LOCA", "LOCA_NATE"),
                         "y": num("LOCA", "LOCA_NATN"), "elevation": num("LOCA", "LOCA_GL"),
                         "total_depth": num("LOCA", "LOCA_FDEP")})
    local = loca["x"].isna() & num("LOCA", "LOCA_LOCX").notna()
    if local.any():                                     # site grid only: usable, but not on a map
        loca.loc[local, "x"] = num("LOCA", "LOCA_LOCX")[local]
        loca.loc[local, "y"] = num("LOCA", "LOCA_LOCY")[local]
        notes.append(f"{int(local.sum())} hole(s) have only site-grid coordinates; they can't go to Google Earth.")
    loca = loca[loca["borehole_id"] != ""].drop_duplicates("borehole_id")
    tables = {t: empty_table(t) for t in TABLE_COLUMNS}
    tables["boreholes"] = loca.reset_index(drop=True)

    names = {}
    if "ABBR" in groups:
        for h, c, d in zip(text("ABBR", "ABBR_HDNG"), text("ABBR", "ABBR_CODE"), text("ABBR", "ABBR_DESC")):
            names[(h, c)] = d
    legend_rows = []
    if "GEOL" in groups:
        geol, leg = text("GEOL", "GEOL_GEOL"), text("GEOL", "GEOL_LEG")
        by_geol = (geol != "").mean() >= (leg != "").mean() and (geol != "").any()
        code, head = (geol.where(geol != "", leg), "GEOL_GEOL") if by_geol else (leg.where(leg != "", geol), "GEOL_LEG")
        lith = pd.DataFrame({"borehole_id": text("GEOL", "LOCA_ID"), "from": num("GEOL", "GEOL_TOP"),
                             "to": num("GEOL", "GEOL_BASE"), "code": code.replace("", "UNKNOWN"),
                             "description": text("GEOL", "GEOL_DESC")})
        open_base = lith["to"].isna()
        if open_base.any():
            notes.append(f"GEOL: {int(open_base.sum())} stratum row(s) without a base depth were left out.")
        tables["lithology"] = lith[~open_base & lith["from"].notna()].reset_index(drop=True)
        for c in dict.fromkeys(tables["lithology"]["code"]):
            full = names.get((head, c)) or names.get(("GEOL_LEG", c)) or names.get(("GEOL_GEOL", c)) or c
            legend_rows.append({"code": c, "name": full.capitalize() if full.isupper() and len(full) > 6 else full})

    tests = []
    if "ISPT" in groups:
        top, n = num("ISPT", "ISPT_TOP"), num("ISPT", "ISPT_NVAL")
        tests.append(pd.DataFrame({"borehole_id": text("ISPT", "LOCA_ID"), "from": top, "to": top + SPT_DRIVE,
                                   "spt_n": n})[top.notna()])
        if n.isna().any():
            notes.append(f"ISPT: {int(n.isna().sum())} test(s) have no N value (often refusal); see the original log.")
    if "CORE" in groups:
        runs = pd.DataFrame({"borehole_id": text("CORE", "LOCA_ID"), "from": num("CORE", "CORE_TOP"),
                             "to": num("CORE", "CORE_BASE"), "rqd": num("CORE", "CORE_RQD"),
                             "recovery": num("CORE", "CORE_PREC")})
        tests.append(runs.dropna(subset=["from", "to"]))
    tests = [t for t in tests if len(t)]
    if tests:
        t = pd.concat(tests, ignore_index=True)
        tables["geotech"] = t.reindex(columns=list(dict.fromkeys(TABLE_COLUMNS["geotech"] + list(t.columns))))
    if "WSTG" in groups:
        w = pd.DataFrame({"borehole_id": text("WSTG", "LOCA_ID"),
                          "date": pd.to_datetime(text("WSTG", "WSTG_DTIM"), errors="coerce", dayfirst=False),
                          "depth": num("WSTG", "WSTG_DPTH")}).dropna(subset=["depth"])
        tables["water_levels"] = w.reset_index(drop=True)
        if len(w):
            notes.append("Water depths are strikes met while drilling, not rested water levels.")

    known = set(tables["boreholes"]["borehole_id"])
    for t, df in tables.items():
        if t != "boreholes" and len(df):
            stray = sorted(set(df["borehole_id"]) - known)
            if stray:
                notes.append(f"{t}: rows for {', '.join(stray[:5])} have no LOCA record and were left out.")
                tables[t] = df[df["borehole_id"].isin(known)].reset_index(drop=True)
    skipped = sorted(g for g in groups if g not in READ and g not in HOUSEKEEPING and len(groups[g]))
    if skipped:
        notes.append("AGS groups not read: " + ", ".join(skipped) + ".")

    title = text("PROJ", "PROJ_NAME") if "PROJ" in groups else pd.Series(dtype=str)
    project = Project(**tables, name=name or (title.iloc[0] if len(title) and title.iloc[0] else path.stem), notes=notes)
    if legend_rows:
        project.legend = project.legend.updated(legend_rows)
    return project
