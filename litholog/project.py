"""In-memory project model: boreholes and their interval / point data."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

from .patterns import Legend

# Columns every table is guaranteed to have after loading.
TABLE_COLUMNS = {
    "boreholes": ["borehole_id", "x", "y", "elevation", "total_depth"],
    "lithology": ["borehole_id", "from", "to", "code", "description"],
    "construction": ["borehole_id", "from", "to", "element", "diameter", "material"],
    "water_levels": ["borehole_id", "date", "depth"],
    "downhole": ["borehole_id", "depth", "parameter", "value", "unit"],
    "geotech": ["borehole_id", "from", "to", "spt_n", "n60", "rqd", "recovery", "weathering"],
    "water_quality": ["borehole_id", "date", "ca", "mg", "na", "k", "cl", "so4", "hco3", "co3", "no3", "f", "ph", "temp", "tds", "ec"],
    "survey": ["borehole_id", "depth", "dip", "azimuth"],
    "assays": ["borehole_id", "from", "to"],
    "fractures": ["borehole_id", "depth", "dip", "dip_direction", "aperture", "yield", "remarks"],
}


def empty_table(name: str) -> pd.DataFrame:
    return pd.DataFrame(columns=TABLE_COLUMNS[name])


@dataclass
class Borehole:
    id: str
    x: float = np.nan
    y: float = np.nan
    elevation: float = np.nan
    total_depth: float = np.nan
    info: dict = field(default_factory=dict)  # any extra collar columns
    lithology: pd.DataFrame = field(default_factory=lambda: empty_table("lithology"))
    construction: pd.DataFrame = field(default_factory=lambda: empty_table("construction"))
    water_levels: pd.DataFrame = field(default_factory=lambda: empty_table("water_levels"))
    downhole: pd.DataFrame = field(default_factory=lambda: empty_table("downhole"))
    geotech: pd.DataFrame = field(default_factory=lambda: empty_table("geotech"))
    water_quality: pd.DataFrame = field(default_factory=lambda: empty_table("water_quality"))
    survey: pd.DataFrame = field(default_factory=lambda: empty_table("survey"))
    assays: pd.DataFrame = field(default_factory=lambda: empty_table("assays"))
    fractures: pd.DataFrame = field(default_factory=lambda: empty_table("fractures"))

    @property
    def has_elevation(self) -> bool:
        return pd.notna(self.elevation)

    @property
    def depth(self) -> float:
        """Deepest known depth: total depth, else deepest logged value."""
        cands = [self.total_depth]
        if len(self.lithology):
            cands.append(self.lithology["to"].max())
        if len(self.construction):
            cands.append(self.construction["to"].max())
        if len(self.downhole):
            cands.append(self.downhole["depth"].max())
        if len(self.geotech):
            cands.append(self.geotech["to"].max())
        if len(self.assays):
            cands.append(self.assays["to"].max())
        cands = [c for c in cands if pd.notna(c)]
        return float(max(cands)) if cands else 0.0

    @property
    def is_deviated(self) -> bool:
        """True when a survey (or a collar dip) takes the hole away from vertical."""
        sv = self.survey_table()
        return bool(len(sv) and (sv["dip"] > -89.5).any())

    def survey_table(self) -> pd.DataFrame:
        """Survey rows with depth, dip (-90 = straight down) and azimuth.

        A hole with no survey rows but a dip and azimuth in the Boreholes sheet is one straight line."""
        sv = self.survey
        if len(sv):
            sv = sv.dropna(subset=["depth", "dip"])
            return sv.assign(azimuth=sv["azimuth"].fillna(0.0))
        dip = pd.to_numeric(self.info.get("dip"), errors="coerce")
        if pd.isna(dip) or dip == 0:
            return empty_table("survey")
        azi = pd.to_numeric(self.info.get("azimuth", 0.0), errors="coerce")
        return pd.DataFrame([{"borehole_id": self.id, "depth": 0.0, "dip": -abs(float(dip)),
                              "azimuth": 0.0 if pd.isna(azi) else float(azi)}])

    def path(self, depths=None) -> np.ndarray:
        """True 3D coordinates (x, y, z) at the given measured depths.

        Without ``depths``: the survey stations plus the bottom of the hole."""
        from .survey import interpolate_path, minimum_curvature

        x = self.x if pd.notna(self.x) else 0.0
        y = self.y if pd.notna(self.y) else 0.0
        z = self.elevation if self.has_elevation else 0.0
        stations = minimum_curvature(x, y, z, self.survey_table())
        if depths is None:
            depths = sorted({s.depth for s in stations} | {float(self.depth)})
        return interpolate_path(stations, depths)

    @property
    def latest_water_level(self) -> float:
        """Depth to water of the most recent reading; NaN when there is none."""
        wl = self.water_levels.dropna(subset=["depth"])
        if not len(wl):
            return np.nan
        dated = wl[wl["date"].notna()]
        return float((dated if len(dated) else wl).iloc[-1]["depth"])


@dataclass
class Project:
    boreholes: pd.DataFrame
    lithology: pd.DataFrame
    construction: pd.DataFrame
    water_levels: pd.DataFrame
    downhole: pd.DataFrame
    geotech: pd.DataFrame = field(default_factory=lambda: empty_table("geotech"))
    water_quality: pd.DataFrame = field(default_factory=lambda: empty_table("water_quality"))
    survey: pd.DataFrame = field(default_factory=lambda: empty_table("survey"))
    assays: pd.DataFrame = field(default_factory=lambda: empty_table("assays"))
    fractures: pd.DataFrame = field(default_factory=lambda: empty_table("fractures"))
    legend: Legend = field(default_factory=Legend)
    name: str = "LithoLog project"
    crs: str = ""  # coordinate system of X and Y, e.g. "EPSG:32643"
    notes: list = field(default_factory=list)  # what the reader assumed or converted, for the data check

    @property
    def ids(self) -> list[str]:
        return list(self.boreholes["borehole_id"])

    def borehole(self, bid: str) -> Borehole:
        rows = self.boreholes[self.boreholes["borehole_id"] == bid]
        if rows.empty:
            raise KeyError(f"Borehole '{bid}' is not in the Boreholes table")
        row = rows.iloc[0].to_dict()
        core = TABLE_COLUMNS["boreholes"]
        info = {k: v for k, v in row.items() if k not in core and _present(v)}

        def sub(df, sort):
            if "borehole_id" not in df.columns:
                return df
            return df[df["borehole_id"] == bid].sort_values(sort).reset_index(drop=True)

        return Borehole(
            id=bid,
            x=row.get("x", np.nan),
            y=row.get("y", np.nan),
            elevation=row.get("elevation", np.nan),
            total_depth=row.get("total_depth", np.nan),
            info=info,
            lithology=sub(self.lithology, "from"),
            construction=sub(self.construction, "from"),
            water_levels=sub(self.water_levels, "date"),
            downhole=sub(self.downhole, ["parameter", "depth"]),
            geotech=sub(self.geotech, "from") if len(self.geotech) else empty_table("geotech"),
            water_quality=sub(self.water_quality, "date") if len(self.water_quality) else empty_table("water_quality"),
            survey=sub(self.survey, "depth") if len(self.survey) else empty_table("survey"),
            assays=sub(self.assays, "from") if len(self.assays) else empty_table("assays"),
            fractures=sub(self.fractures, "depth") if len(self.fractures) else empty_table("fractures"),
        )

    def __iter__(self):
        return (self.borehole(b) for b in self.ids)

    def __len__(self) -> int:
        return len(self.boreholes)

    def __getitem__(self, item):
        if isinstance(item, int):
            return self.borehole(self.ids[item])
        return self.borehole(str(item))

    def __contains__(self, item) -> bool:
        return str(item) in self.ids

    @property
    def borehole_ids(self) -> list[str]:
        return self.ids

    @property
    def lithology_codes(self) -> list[str]:
        if "code" in self.lithology.columns:
            return sorted([str(c) for c in self.lithology["code"].dropna().unique().tolist()])
        return []

    @property
    def has_water_table(self) -> bool:
        return len(self.water_levels) > 0

    @property
    def total_depth(self) -> float:
        if "total_depth" in self.boreholes.columns:
            td = self.boreholes["total_depth"].dropna().sum()
            if pd.notna(td) and td > 0:
                return float(td)
        if "to" in self.lithology.columns:
            return float(self.lithology["to"].dropna().max() or 0.0)
        return 0.0

    def to_excel(self, path):
        from .io import write_project
        return write_project(self, path)

    @property
    def grade_columns(self) -> list[str]:
        """Numeric columns of the Assays sheet that can be modelled."""
        skip = {"borehole_id", "sample_id", "from", "to", "length", "mid"}
        return [c for c in self.assays.columns if c not in skip
                and pd.to_numeric(self.assays[c], errors="coerce").notna().any()]

    def load_legend(self, path):
        from .io import load_legend

        self.legend = load_legend(path, self.legend)

    def export_pdf_logs(self, out_path, style=None):
        """All the strip logs in one PDF, borehole after borehole."""
        import matplotlib.pyplot as plt
        from matplotlib.backends.backend_pdf import PdfPages

        from .striplog import striplog_pages

        out = Path(out_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        with PdfPages(out) as pdf:
            for bh in (self.borehole(i) for i in self.ids):
                for fig in striplog_pages(bh, self.legend, style):
                    pdf.savefig(fig)
                    plt.close(fig)
        return out


def _present(v) -> bool:
    if v is None:
        return False
    if isinstance(v, float) and np.isnan(v):
        return False
    return str(v).strip() != "" and v is not pd.NaT
