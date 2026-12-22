"""Downhole compositing of assays.

Length-weighted composites with top cuts. A composite is only given a grade where enough of its
length was assayed, so an unsampled gap is never filled with the grade beside it. With ``contacts``
the composites start again at every contact, so no composite mixes two geological domains.
"""

from __future__ import annotations

from typing import Optional

import numpy as np
import pandas as pd


def composite_assays(
    df: pd.DataFrame,
    composite_length: float = 1.0,
    min_length: float = 0.5,
    elements: Optional[list[str]] = None,
    top_cuts: Optional[dict[str, float]] = None,
    min_coverage: float = 0.5,
    contacts: Optional[dict] = None,
) -> pd.DataFrame:
    """Fixed-length downhole composites.

    Parameters
    ----------
    df : table with borehole_id, from, to and one or more grade columns.
    composite_length : target composite length (m).
    min_length : a shorter piece left at the end of a hole or domain is dropped (m).
    elements : grade columns; every numeric column when omitted.
    top_cuts : highest value allowed per element before averaging, e.g. {"Au": 25.0}.
    min_coverage : share of a composite's length that must be assayed for it to get a grade.
    contacts : {borehole_id: [depth, ...]} depths where compositing starts again.
    """
    core = ["borehole_id", "from", "to", "length", "mid"]
    if composite_length <= 0:
        raise ValueError("Composite length must be greater than zero")
    if df.empty:
        return pd.DataFrame(columns=core + list(elements or []))
    top_cuts = top_cuts or {}
    if elements is None:
        elements = [c for c in df.columns if c not in core and pd.api.types.is_numeric_dtype(df[c])]

    rows = []
    for bid, g in df.groupby("borehole_id", sort=False):
        g = g.dropna(subset=["from", "to"])
        g = g[g["to"] > g["from"]].sort_values("from")
        if g.empty:
            continue
        f, t = g["from"].to_numpy(float), g["to"].to_numpy(float)
        V = np.column_stack([pd.to_numeric(g[e], errors="coerce").to_numpy(float) for e in elements]) \
            if elements else np.empty((len(g), 0))
        for j, e in enumerate(elements):
            if e in top_cuts:
                V[:, j] = np.minimum(V[:, j], top_cuts[e])  # NaN stays NaN
        start, end = f.min(), t.max()
        stops = [start] + sorted(c for c in set((contacts or {}).get(bid, ())) if start < c < end) + [end]
        for a, b in zip(stops[:-1], stops[1:]):
            n = int(np.ceil((b - a) / composite_length - 1e-9))
            for i in range(n):
                c0 = a + i * composite_length
                c1 = min(c0 + composite_length, b)
                if c1 - c0 < min(min_length, composite_length) - 1e-9:
                    continue
                w = np.clip(np.minimum(t, c1) - np.maximum(f, c0), 0, None)
                if w.sum() <= 0:
                    continue
                row = {"borehole_id": bid, "from": round(c0, 3), "to": round(c1, 3),
                       "length": round(c1 - c0, 3), "mid": round((c0 + c1) / 2, 3)}
                for j, e in enumerate(elements):
                    ok = np.isfinite(V[:, j])
                    got = w[ok].sum()
                    enough = got > 0 and got >= min_coverage * (c1 - c0) - 1e-9
                    row[e] = float(w[ok] @ V[ok, j] / got) if enough else np.nan
                rows.append(row)
    return pd.DataFrame(rows, columns=core + list(elements))


def grade_statistics(values, weights=None) -> dict:
    """Summary statistics used to choose a top cut."""
    v = np.asarray(values, float)
    ok = np.isfinite(v)
    v = v[ok]
    if not len(v):
        return {"n": 0}
    w = np.ones(len(v)) if weights is None else np.asarray(weights, float)[ok]
    mean = float(np.average(v, weights=w))
    sd = float(np.sqrt(np.average((v - mean) ** 2, weights=w)))
    p = np.percentile(v, [25, 50, 75, 90, 95, 97.5, 99])
    return {"n": int(len(v)), "min": float(v.min()), "p25": p[0], "median": p[1], "mean": mean, "p75": p[2],
            "p90": p[3], "p95": p[4], "p97_5": p[5], "p99": p[6], "max": float(v.max()), "std": sd,
            "cv": sd / mean if mean else np.nan}
