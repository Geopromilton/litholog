"""Read projects from Excel workbooks or CSV folders, and write the input template.

Headers are matched loosely: case, spaces, units in brackets and common
synonyms are ignored, so "Borehole ID", "BH_ID" and "Well" all work.
"""

from __future__ import annotations

import re
from pathlib import Path

import numpy as np
import pandas as pd

from .patterns import DEFAULT_LEGEND, PATTERNS, Legend
from .ags import load_ags, looks_like_ags
from .project import TABLE_COLUMNS, Project, empty_table

SHEET_ALIASES = {
    "boreholes": ["boreholes", "borehole", "collars", "collar", "locations", "wells", "sites"],
    "lithology": ["lithology", "litho", "strata", "lithologs", "litholog", "geology"],
    "construction": ["construction", "well_construction", "casing", "completion"],
    "water_levels": ["water_levels", "water_level", "waterlevels", "wl", "swl"],
    "downhole": ["downhole", "downhole_data", "geophysics", "logs", "measurements"],
    "geotech": ["geotech", "geotechnical", "spt", "rqd", "coring", "core_recovery"],
    "water_quality": ["water_quality", "waterquality", "hydrochem", "chemistry", "water_chemistry", "wq"],
    "survey": ["survey", "surveys", "deviation", "trajectory", "directional"],
    "assays": ["assays", "assay", "grades", "geochem", "chemistry_intervals"],
    "fractures": ["fractures", "fracture", "joints", "discontinuities", "structural"],
    "legend": ["legend", "lithology_legend", "codes", "lithology_codes"],
}

COLUMN_ALIASES = {
    "boreholes": {
        "borehole_id": ["borehole_id", "borehole", "bh_id", "bh", "well_id", "well", "id", "hole_id", "name"],
        "x": ["x", "easting", "longitude", "lon", "long"],
        "y": ["y", "northing", "latitude", "lat"],
        "elevation": ["elevation", "elev", "rl", "ground_level", "ground_elevation", "gl", "z"],
        "dip": ["dip", "collar_dip", "hole_dip"],
        "azimuth": ["azimuth", "collar_azimuth", "hole_azimuth"],
        "total_depth": ["total_depth", "td", "depth", "drilled_depth", "total_drilled_depth"],
    },
    "lithology": {
        "borehole_id": ["borehole_id", "borehole", "bh_id", "bh", "well_id", "well", "id", "hole_id"],
        "from": ["from", "depth_from", "top", "from_depth", "top_depth"],
        "to": ["to", "depth_to", "bottom", "to_depth", "bottom_depth", "base"],
        "code": ["code", "lithology_code", "litho_code", "lith_code", "rock_code", "lithology"],
        "description": ["description", "desc", "remarks", "log_description"],
    },
    "construction": {
        "borehole_id": ["borehole_id", "borehole", "bh_id", "bh", "well_id", "well", "id", "hole_id"],
        "from": ["from", "depth_from", "top"],
        "to": ["to", "depth_to", "bottom"],
        "element": ["element", "type", "component", "item"],
        "diameter": ["diameter", "dia", "size"],
        "material": ["material", "remarks"],
    },
    "water_levels": {
        "borehole_id": ["borehole_id", "borehole", "bh_id", "bh", "well_id", "well", "id", "hole_id"],
        "date": ["date", "measured_on", "date_measured"],
        "depth": ["depth", "depth_to_water", "dtw", "swl", "water_level", "wl"],
    },
    "downhole": {
        "borehole_id": ["borehole_id", "borehole", "bh_id", "bh", "well_id", "well", "id", "hole_id"],
        "depth": ["depth", "md"],
        "parameter": ["parameter", "param", "variable", "log", "curve"],
        "value": ["value", "reading", "val"],
        "unit": ["unit", "units"],
    },
    "geotech": {
        "borehole_id": ["borehole_id", "borehole", "bh_id", "bh", "well_id", "well", "id", "hole_id"],
        "from": ["from", "depth_from", "top", "from_depth"],
        "to": ["to", "depth_to", "bottom", "to_depth"],
        "spt_n": ["spt_n", "spt", "n_value", "n", "blows"],
        "n60": ["n60", "n_60", "spt_n60", "corrected_n"],
        "rqd": ["rqd", "rqd_pct", "rqd_%", "rock_quality"],
        "recovery": ["recovery", "tcr", "scr", "core_recovery", "cr_%", "rec_%"],
        "weathering": ["weathering", "grade", "weathering_grade"],
    },
    "water_quality": {
        "borehole_id": ["borehole_id", "borehole", "bh_id", "bh", "well_id", "well", "id", "hole_id", "sample_id"],
        "date": ["date", "sampled_on", "date_sampled"],
        "ca": ["ca", "calcium", "ca2"],
        "mg": ["mg", "magnesium", "mg2"],
        "na": ["na", "sodium", "na_plus"],
        "k": ["k", "potassium", "k_plus"],
        "cl": ["cl", "chloride", "chlorine"],
        "so4": ["so4", "sulfate", "sulphate", "so42"],
        "hco3": ["hco3", "bicarbonate"],
        "co3": ["co3", "carbonate"],
        "no3": ["no3", "nitrate"],
        "f": ["f", "fluoride"],
        "ph": ["ph"],
        "temp": ["temp", "temperature", "temp_c", "water_temperature"],
        "tds": ["tds", "total_dissolved_solids"],
        "ec": ["ec", "electrical_conductivity", "conductivity"],
    },
    "survey": {
        "borehole_id": ["borehole_id", "borehole", "bh_id", "bh", "well_id", "well", "id", "hole_id"],
        "depth": ["depth", "md", "measured_depth"],
        "dip": ["dip"],
        "azimuth": ["azimuth", "azi", "bearing", "dir", "azm"],
    },
    "assays": {
        "borehole_id": ["borehole_id", "borehole", "bh_id", "bh", "well_id", "well", "id", "hole_id", "sample_id"],
        "from": ["from", "depth_from", "top", "from_depth"],
        "to": ["to", "depth_to", "bottom", "to_depth"],
    },
    "fractures": {
        "borehole_id": ["borehole_id", "borehole", "bh_id", "bh", "well_id", "well", "id", "hole_id"],
        "depth": ["depth", "md"],
        "dip": ["dip", "dip_angle"],
        "dip_direction": ["dip_direction", "dip_dir", "azimuth", "dir"],
        "aperture": ["aperture", "width"],
        "yield": ["yield", "flow", "water_yield"],
        "remarks": ["remarks", "desc", "description"],
    },
}

NUMERIC = {
    "boreholes": ["x", "y", "elevation", "total_depth"],
    "lithology": ["from", "to"],
    "construction": ["from", "to", "diameter"],
    "water_levels": ["depth"],
    "downhole": ["depth", "value"],
    "geotech": ["from", "to", "spt_n", "n60", "rqd", "recovery"],
    "water_quality": ["ca", "mg", "na", "k", "cl", "so4", "hco3", "co3", "no3", "f", "ph", "temp", "tds", "ec"],
    "survey": ["depth", "dip", "azimuth"],
    "assays": ["from", "to"],
    "fractures": ["depth", "dip", "dip_direction", "aperture", "yield"],
}


def normalize(name) -> str:
    s = re.sub(r"[\(\[].*?[\)\]]", "", str(name)).strip().lower()
    return re.sub(r"[^a-z0-9]+", "_", s).strip("_")


def _match_table(sheet_name: str):
    n = normalize(sheet_name)
    for table, aliases in SHEET_ALIASES.items():
        if n in aliases:
            return table
    return None


def to_number(col, notes: list | None = None, what: str = "") -> pd.Series:
    """Numbers from a spreadsheet column. "<0.05" (below detection) is read as half the limit."""
    out = pd.to_numeric(col, errors="coerce")
    text = col[out.isna() & col.notna()].astype(str).str.strip()
    if len(text):
        clean = text.str.replace(",", "", regex=False)
        out = out.astype(float)
        out[clean.index] = pd.to_numeric(clean, errors="coerce")
        low = clean.str.extract(r"^<\s*([\d.]+)$")[0].dropna()
        if len(low):
            out[low.index] = pd.to_numeric(low, errors="coerce") / 2
            if notes is not None:
                notes.append(f"{what}: {len(low)} value(s) below detection read as half the detection limit")
    return out


def _survey_dips(df, notes):
    """Bring the ways of writing hole inclination to dip below horizontal (-90 = straight down)."""
    inc = next((c for c in ("inclination", "inc") if c in df.columns), None)
    dip = to_number(df["dip"])
    if not dip.notna().any() and inc:
        # Directional-survey convention: inclination from vertical, 0 = straight down.
        df["dip"] = to_number(df[inc]) - 90.0
        if notes is not None:
            notes.append(f"Survey: '{inc}' read as the angle from vertical (0 = straight down)")
        return
    if dip.notna().any() and (dip.dropna() >= 0).all() and (dip > 0).any():
        df["dip"] = -dip
        if notes is not None:
            notes.append("Survey: dips are all positive, so they were read as degrees below horizontal")


def _standardize(df: pd.DataFrame, table: str, notes: list | None = None) -> pd.DataFrame:
    df = df.dropna(how="all").copy()
    aliases = COLUMN_ALIASES.get(table, {})
    rename, used = {}, set()
    norm = {c: normalize(c) for c in df.columns}
    # Exact canonical names first, then synonyms in priority order.
    for canon, alts in aliases.items():
        for alt in alts:
            hit = next((c for c, n in norm.items() if n == alt and c not in used), None)
            if hit is not None:
                rename[hit] = canon
                used.add(hit)
                break
    for c, n in norm.items():
        if c not in used:
            rename[c] = n
    df = df.rename(columns=rename)
    df = df.loc[:, ~df.columns.duplicated()]
    for col in TABLE_COLUMNS.get(table, []):
        if col not in df.columns:
            df[col] = np.nan
    if "borehole_id" in df.columns:
        df = df[df["borehole_id"].notna()]
        df["borehole_id"] = df["borehole_id"].map(_clean_id)
    if table == "water_quality" and "alkalinity" in df.columns:
        # Laboratories report total alkalinity as CaCO3: 1 mg/L CaCO3 = 1.2192 mg/L HCO3.
        alk = to_number(df["alkalinity"]) * 1.2192
        used_alk = int((df["hco3"].isna() & alk.notna()).sum())
        df["hco3"] = to_number(df["hco3"]).fillna(alk)
        if used_alk and notes is not None:
            notes.append(f"Water quality: HCO3 of {used_alk} sample(s) calculated from Alkalinity as CaCO3 (x 1.2192)")
    if table == "survey":
        _survey_dips(df, notes)
    for col in NUMERIC.get(table, []):
        df[col] = to_number(df[col], notes if table in ("water_quality", "assays") else None, f"{table}: {col}")
    if table == "lithology":
        df["code"] = df["code"].map(lambda v: "" if pd.isna(v) else str(v).strip().upper())
    if table == "construction":
        df["element"] = df["element"].map(canonical_element)
    if table in ("water_levels", "water_quality") and "date" in df.columns:
        df["date"] = df["date"].map(parse_date)
    if table == "assays":
        for c in df.columns:
            if c in ("borehole_id", "from", "to"):
                continue
            num = to_number(df[c], notes, f"Assays: {c}")
            if num.notna().any():  # sample numbers and remarks stay as text
                df[c] = num
    return df.reset_index(drop=True)


def parse_date(v):
    """ISO dates (2025-03-13) as-is; otherwise Indian/European day-first (13-03-2025)."""
    if pd.isna(v) or str(v).strip() == "":
        return pd.NaT
    if isinstance(v, (pd.Timestamp, np.datetime64)) or hasattr(v, "year"):
        return pd.Timestamp(v)
    text = str(v).strip()
    iso = re.match(r"^\d{4}[-/]", text) is not None
    return pd.to_datetime(text, errors="coerce", dayfirst=not iso, yearfirst=iso)


def _clean_id(v) -> str:
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return str(v).strip()


ELEMENTS = {
    "casing": ["casing", "plain_casing", "blank_casing", "blank", "plain", "pipe", "riser"],
    "screen": ["screen", "slotted", "slotted_pipe", "slotted_casing", "filter", "strainer"],
    "gravel_pack": ["gravel_pack", "gravel", "filter_pack", "pack", "shrouding"],
    "seal": ["seal", "grout", "cement", "bentonite", "clay_seal", "sanitary_seal"],
    "open_hole": ["open_hole", "open", "openhole", "uncased"],
}


def canonical_element(v) -> str:
    n = normalize(v) if pd.notna(v) else ""
    for canon, alts in ELEMENTS.items():
        if n in alts:
            return canon
    return n or "casing"


GMS_SUFFIXES = (".txt", ".dat", ".tsv", ".bor")


def load_project(path, name: str | None = None, legend=None) -> Project:
    """Load an Excel workbook, a folder of CSV files, an AGS4 file or a GMS borehole text file.

    ``legend`` (a file path or Legend) overrides/extends the lithology codes.
    """
    path = Path(path)
    if path.is_file() and path.suffix.lower() != ".xlsx" and (path.suffix.lower() == ".ags" or looks_like_ags(path)):
        project = load_ags(path, name=name)
    elif path.is_file() and (path.suffix.lower() in GMS_SUFFIXES or _looks_like_gms(path)):
        project = load_gms(path, name=name)
    else:
        project = _load_tables(path, name)
    if legend is not None:
        project.legend = legend if isinstance(legend, Legend) else load_legend(legend, project.legend)
    return project


def load_legend(path, base: Legend | None = None) -> Legend:
    """Read a legend table (CSV or Excel): Code, Name, Color, Pattern[, Group]."""
    path = Path(path)
    if path.suffix.lower() in (".xlsx", ".xls"):
        sheets = pd.read_excel(path, sheet_name=None)
        df = next((d for n, d in sheets.items() if _match_table(n) == "legend"), next(iter(sheets.values())))
    else:
        df = pd.read_csv(path, sep=None, engine="python")
    df = df.dropna(how="all").copy()
    df.columns = [normalize(c) for c in df.columns]
    df = df.rename(columns={"colour": "color", "fill": "color", "lithology": "name",
                            "material": "code", "material_id": "code", "id": "code"})
    df["code"] = df["code"].map(_clean_id)
    return (base or Legend()).updated(df.to_dict("records"))


def _looks_like_gms(path: Path) -> bool:
    if path.suffix.lower() != ".csv":
        return False
    head = {normalize(c) for c in pd.read_csv(path, sep=None, engine="python", nrows=0).columns}
    return {"x", "y", "z"} <= head and bool(head & {"material", "mat", "material_id", "matid"})


def load_gms(path, name: str | None = None) -> Project:
    """Read a GMS borehole file (columns Name, X, Y, Z, Material).

    Each row is the top elevation of a contact and the material below it; the
    last row of a hole marks its bottom. Depths are converted to m below the
    first (collar) elevation, and material IDs become lithology codes.
    """
    path = Path(path)
    df = pd.read_csv(path, sep=None, engine="python")
    df.columns = [normalize(c) for c in df.columns]
    alias = {"hole_id": "name", "hid": "name", "borehole": "name", "borehole_id": "name", "id": "name",
             "elev": "z", "elevation": "z", "mat": "material", "material_id": "material",
             "matid": "material"}
    df = df.rename(columns={c: alias.get(c, c) for c in df.columns})
    missing = {"name", "x", "y", "z", "material"} - set(df.columns)
    if missing:
        raise ValueError(f"{path.name}: GMS borehole file needs columns Name, X, Y, Z, Material "
                         f"(missing: {', '.join(sorted(missing))})")
    df = df.dropna(subset=["name", "z"])
    df["name"] = df["name"].map(_clean_id)
    for c in ("x", "y", "z"):
        df[c] = pd.to_numeric(df[c], errors="coerce")

    collars, liths = [], []
    for bid, g in df.groupby("name", sort=False):
        g = g.sort_values("z", ascending=False, kind="stable")
        top = g["z"].iloc[0]
        zs, mats = list(g["z"]), [_clean_id(m) if pd.notna(m) else "" for m in g["material"]]
        collars.append({"borehole_id": bid, "x": g["x"].iloc[0], "y": g["y"].iloc[0],
                        "elevation": top, "total_depth": round(top - zs[-1], 3)})
        for i in range(len(zs) - 1):
            f, t = round(top - zs[i], 3), round(top - zs[i + 1], 3)
            if t <= f:
                continue
            if liths and liths[-1]["borehole_id"] == bid and liths[-1]["code"] == mats[i] \
                    and abs(liths[-1]["to"] - f) < 1e-9:
                liths[-1]["to"] = t  # merge repeated material rows
            else:
                liths.append({"borehole_id": bid, "from": f, "to": t, "code": mats[i], "description": ""})

    tables = {t: empty_table(t) for t in TABLE_COLUMNS}
    tables["boreholes"] = pd.DataFrame(collars, columns=TABLE_COLUMNS["boreholes"])
    tables["lithology"] = pd.DataFrame(liths, columns=TABLE_COLUMNS["lithology"])
    return Project(**tables, name=name or path.stem)


WORKBOOK = {  # table -> (sheet name, printed column headings)
    "boreholes": ("Boreholes", {"borehole_id": "Borehole ID", "x": "X", "y": "Y",
                                "elevation": "Elevation (m amsl)", "total_depth": "Total depth (m)"}),
    "lithology": ("Lithology", {"borehole_id": "Borehole ID", "from": "From (m)", "to": "To (m)", "code": "Code",
                                "description": "Description"}),
    "construction": ("Construction", {"borehole_id": "Borehole ID", "from": "From (m)", "to": "To (m)",
                                      "element": "Element", "diameter": "Diameter (mm)", "material": "Material"}),
    "water_levels": ("WaterLevels", {"borehole_id": "Borehole ID", "date": "Date",
                                     "depth": "Depth to water (m bgl)"}),
    "downhole": ("Downhole", {"borehole_id": "Borehole ID", "depth": "Depth (m)", "parameter": "Parameter",
                              "value": "Value", "unit": "Unit"}),
    "geotech": ("Geotech", {"borehole_id": "Borehole ID", "from": "From (m)", "to": "To (m)", "spt_n": "SPT N",
                            "n60": "N60", "rqd": "RQD (%)", "recovery": "Recovery (%)",
                            "weathering": "Weathering"}),
    "water_quality": ("WaterQuality", {"borehole_id": "Borehole ID", "date": "Date", "ca": "Ca (mg/L)",
                                       "mg": "Mg (mg/L)", "na": "Na (mg/L)", "k": "K (mg/L)", "cl": "Cl (mg/L)",
                                       "so4": "SO4 (mg/L)", "hco3": "HCO3 (mg/L)", "co3": "CO3 (mg/L)",
                                       "no3": "NO3 (mg/L)", "f": "F (mg/L)", "ph": "pH", "temp": "Temperature (C)", "tds": "TDS (mg/L)", "ec": "EC (uS/cm)"}),
    "survey": ("Survey", {"borehole_id": "Borehole ID", "depth": "Depth (m)", "dip": "Dip (deg)",
                          "azimuth": "Azimuth (deg)"}),
    "assays": ("Assays", {"borehole_id": "Borehole ID", "from": "From (m)", "to": "To (m)"}),
    "fractures": ("Fractures", {"borehole_id": "Borehole ID", "depth": "Depth (m)", "dip": "Dip (deg)",
                                "dip_direction": "Dip direction (deg)", "aperture": "Aperture (mm)",
                                "yield": "Yield (lps)", "remarks": "Remarks"}),
}


def write_project(project: Project, path) -> Path:
    """Save every table of a project as a LithoLog workbook that ``load_project`` reads back."""
    path = Path(path)
    used = set(project.lithology["code"])
    types = sorted(project.legend, key=lambda t: t.code not in used)
    legend = pd.DataFrame([{"Code": t.code, "Name": t.name, "Color": t.color, "Pattern": t.pattern,
                            "Group": t.group} for t in types])
    with pd.ExcelWriter(path, engine="openpyxl") as xw:
        pd.DataFrame(_INSTRUCTIONS, columns=["Topic", "Notes"]).to_excel(xw, sheet_name="Instructions", index=False)
        for table, (sheet, heads) in WORKBOOK.items():
            df = getattr(project, table)
            if table not in ("boreholes", "lithology", "construction", "water_levels", "downhole") and not len(df):
                continue
            extra = [c for c in df.columns if c not in heads]
            df = df.reindex(columns=list(heads) + extra)
            if table == "boreholes" and project.crs and "crs" not in extra:
                df = df.assign(CRS=project.crs)
            df.rename(columns=heads).to_excel(xw, sheet_name=sheet, index=False)
        legend.to_excel(xw, sheet_name="Legend", index=False)
        _style_workbook(xw.book)
    return path


def _load_tables(path: Path, name: str | None) -> Project:
    raw: dict[str, pd.DataFrame] = {}
    if path.is_dir():
        for f in sorted(path.glob("*.csv")):
            table = _match_table(f.stem)
            if table:
                raw[table] = pd.read_csv(f)
    elif path.suffix.lower() == ".csv":
        raise ValueError("Give the folder that holds the CSV files, not a single CSV")
    else:
        for sheet, df in pd.read_excel(path, sheet_name=None).items():
            table = _match_table(sheet)
            if table and table not in raw:
                raw[table] = df
    if "boreholes" not in raw and "lithology" not in raw:
        raise ValueError(
            f"No 'Boreholes' or 'Lithology' sheet found in {path}. "
            "Run `litholog template` to get a correctly laid-out workbook."
        )

    notes: list[str] = []
    tables = {t: _standardize(raw[t], t, notes) if t in raw else empty_table(t) for t in TABLE_COLUMNS}

    # Boreholes present only in data tables still get a (location-less) collar row.
    known = set(tables["boreholes"]["borehole_id"])
    extra = []
    for t in (t for t in TABLE_COLUMNS if t != "boreholes"):
        for bid in tables[t]["borehole_id"]:
            if bid not in known:
                known.add(bid)
                extra.append({"borehole_id": bid})
    if extra:
        tables["boreholes"] = pd.concat([tables["boreholes"], pd.DataFrame(extra)], ignore_index=True)

    legend = Legend()
    if "legend" in raw:
        leg = raw["legend"].dropna(how="all").copy()
        leg.columns = [normalize(c) for c in leg.columns]
        leg = leg.rename(columns={"colour": "color", "fill": "color", "lithology": "name"})
        legend = legend.updated(leg.to_dict("records"))

    crs = ""
    if "crs" in tables["boreholes"]:
        named = tables["boreholes"].pop("crs").dropna().astype(str).str.strip()
        crs = _crs_text(named.iloc[0]) if len(named) else ""
    return Project(**tables, legend=legend, name=name or path.stem, notes=notes, crs=crs)


def _crs_text(v) -> str:
    """"32643", "32643.0" or "EPSG:32643" -> "EPSG:32643"."""
    v = re.sub(r"\.0$", "", str(v).strip())
    return f"EPSG:{v}" if v.isdigit() else v


# ---------------------------------------------------------------------------
# Template
# ---------------------------------------------------------------------------

_INSTRUCTIONS = [
    ("LithoLog input workbook", ""),
    ("", ""),
    ("How to use", "Fill in the sheets below (keep the sheet names), save, then run:"),
    ("", "litholog striplog this_file.xlsx"),
    ("", ""),
    ("Boreholes", "One row per borehole. Borehole ID is required; any extra columns you add "
                  "(Location, Date, Drilling method, Logged by, ...) are printed in the log header."),
    ("Lithology", "One row per interval: Borehole ID, From (m), To (m), Code, Description. "
                  "Codes come from the Legend sheet; add your own codes there."),
    ("Construction", "Optional. Element = casing, screen, gravel pack, seal (grout) or open hole; "
                     "Diameter in mm."),
    ("WaterLevels", "Optional. Depth to water in m below ground level, with date."),
    ("Downhole", "Optional. Long format: one row per reading (Depth, Parameter, Value, Unit), "
                 "e.g. resistivity, gamma, EC, yield."),
    ("Geotech", "Optional. Borehole ID, From, To, SPT N, RQD (%), Recovery (%), Weathering."),
    ("Survey", "Optional. Borehole ID, Depth, Dip (degrees, -90 = straight down), Azimuth (degrees from north). "
               "Holes without a survey are vertical, unless Boreholes gives a Dip and Azimuth."),
    ("Assays", "Optional. Borehole ID, From, To, then one column per element (e.g. Fe_pct, Au_gpt) and, if "
               "measured, Density. \"<0.01\" is read as half the detection limit."),
    ("Fractures", "Optional. Borehole ID, Depth, Dip, Dip direction, Aperture, Yield."),
    ("WaterQuality", "Optional. Borehole ID, Date, Ca, Mg, Na, K, HCO3 (or Alkalinity as CaCO3), CO3, Cl, SO4, "
                     "NO3 in mg/L, pH, TDS and EC."),
    ("CRS", "Optional column in Boreholes: the EPSG code of X and Y, e.g. EPSG:32643. Used for Google Earth, "
            "latitude/longitude boundaries and DEMs."),
    ("Legend", "Code, Name, Color (hex like #F3E196), Pattern. Patterns can be combined with '+', "
               "e.g. crosses+fractures. Available patterns: " + ", ".join(PATTERNS)),
    ("", ""),
    ("Depths", "All depths are metres below ground level (m bgl). Elevation in m above mean sea level."),
]

_EXAMPLE = {
    "Boreholes": pd.DataFrame([
        {"Borehole ID": "BH-01", "Easting": 650120.0, "Northing": 1689340.0, "Elevation (m amsl)": 482.5,
         "Total depth (m)": 60.0, "Location": "Example site", "Date": "2025-03-12",
         "Drilling method": "DTH", "Logged by": ""},
        {"Borehole ID": "BH-02", "Easting": 650410.0, "Northing": 1689105.0, "Elevation (m amsl)": 479.0,
         "Total depth (m)": 45.0, "Location": "Example site", "Date": "2025-03-14",
         "Drilling method": "DTH", "Logged by": ""},
    ]),
    "Lithology": pd.DataFrame([
        ("BH-01", 0, 1.5, "RSOIL", "Red sandy soil"),
        ("BH-01", 1.5, 9, "WGRA", "Highly weathered pink granite"),
        ("BH-01", 9, 14, "FGRA", "Fractured granite, water struck at 12 m"),
        ("BH-01", 14, 60, "GRA", "Massive grey granite"),
        ("BH-02", 0, 2, "RSOIL", "Red soil"),
        ("BH-02", 2, 11, "WGN", "Weathered gneiss"),
        ("BH-02", 11, 45, "GN", "Hard gneiss"),
    ], columns=["Borehole ID", "From (m)", "To (m)", "Code", "Description"]),
    "Construction": pd.DataFrame([
        ("BH-01", 0, 15, "casing", 165, "PVC"),
        ("BH-01", 15, 60, "open hole", 150, ""),
        ("BH-02", 0, 12, "casing", 165, "MS"),
        ("BH-02", 12, 45, "open hole", 150, ""),
    ], columns=["Borehole ID", "From (m)", "To (m)", "Element", "Diameter (mm)", "Material"]),
    "WaterLevels": pd.DataFrame([
        ("BH-01", "2025-03-13", 11.2),
        ("BH-02", "2025-03-15", 9.8),
    ], columns=["Borehole ID", "Date", "Depth to water (m bgl)"]),
    "Downhole": pd.DataFrame(columns=["Borehole ID", "Depth (m)", "Parameter", "Value", "Unit"]),
}


def write_template(path, example: bool = True) -> Path:
    """Write an empty (or example-filled) input workbook."""
    path = Path(path)
    sheets = {k: (v if example else v.iloc[0:0]) for k, v in _EXAMPLE.items()}
    legend = pd.DataFrame([
        {"Code": t.code, "Name": t.name, "Color": t.color, "Pattern": t.pattern, "Group": t.group}
        for t in DEFAULT_LEGEND.values()
    ])
    with pd.ExcelWriter(path, engine="openpyxl") as xw:
        pd.DataFrame(_INSTRUCTIONS, columns=["Topic", "Notes"]).to_excel(xw, sheet_name="Instructions", index=False)
        for name, df in sheets.items():
            df.to_excel(xw, sheet_name=name, index=False)
        legend.to_excel(xw, sheet_name="Legend", index=False)
        _style_workbook(xw.book)
    return path


def _style_workbook(book):
    from openpyxl.styles import Font, PatternFill

    head_fill = PatternFill("solid", fgColor="1F3A5F")
    for ws in book.worksheets:
        for cell in ws[1]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = head_fill
        ws.freeze_panes = "A2"
        for col in ws.columns:
            width = max(len(str(c.value or "")) for c in col)
            ws.column_dimensions[col[0].column_letter].width = min(max(12, width + 2), 90)
    legend = book["Legend"]
    for row in legend.iter_rows(min_row=2):
        color = str(row[2].value or "").lstrip("#")
        if re.fullmatch(r"[0-9A-Fa-f]{6}", color):
            row[2].fill = PatternFill("solid", fgColor=color.upper())
