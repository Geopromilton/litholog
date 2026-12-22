"""Model validation: leave-one-out cross-validation, method comparison and model uncertainty.

Each borehole is removed in turn, its log is predicted at its location from the remaining
boreholes, and the prediction is scored against the real log:

* lithology match: share of the drilled depth where the predicted unit is the logged unit;
* per unit: detection rate (logged occurrences that the prediction also shows there), false
  alarms (predicted occurrences the hole does not have), error in the depth of each occurrence's
  top, and error in the total thickness;
* methods compared: horizon model (IDW and kriging), voxel (indicator) model and - as the
  baseline any model must beat - simply copying the nearest borehole.

Model uncertainty: unit volumes from the different methods (their spread is a practical
uncertainty range) and the distance from every point of the study area to the nearest borehole.
"""

from __future__ import annotations

import copy
from pathlib import Path

import numpy as np
import pandas as pd

from .correlate import units
from .style import NAVY, halo, paper

METHODS = {
    "horizons_custom": "Horizons · your settings",
    "horizons_idw": "Horizons · IDW",
    "horizons_kriging": "Horizons · kriging",
    "voxel": "Voxel · indicator IDW",
    "nearest": "Nearest borehole (baseline)",
}


def _log(bh):
    """[(top_depth, bottom_depth, code)] of a borehole."""
    return [(-u.top, -u.bot, u.code) for u in units(bh, datum="depth")]


def _subset(project, drop_id):
    p = copy.copy(project)
    p.boreholes = project.boreholes[project.boreholes["borehole_id"] != drop_id]
    p.lithology = project.lithology[project.lithology["borehole_id"] != drop_id]
    return p


def _voxel_log(others, x, y, dz: float = 0.5, power: float = 2.0):
    """Indicator-IDW prediction at a point (depth datum), as in the voxel model."""
    xs = np.array([o[0] for o in others])
    ys = np.array([o[1] for o in others])
    w = 1.0 / np.maximum(np.hypot(xs - x, ys - y), 1e-6) ** power
    depth = np.average([o[2][-1][1] for o in others], weights=w)
    samples = np.arange(dz / 2, depth, dz)
    codes = []
    for s in samples:
        score = {}
        for wi, (_, _, log) in zip(w, others):
            c = next((c for t, b, c in log if t <= s < b), None)
            if c is not None:
                score[c] = score.get(c, 0.0) + wi
        codes.append(max(score, key=score.get) if score else None)
    out = []
    for s, c in zip(samples, codes):
        if c is None:
            continue
        if out and out[-1][2] == c and abs(out[-1][1] - (s - dz / 2)) < 1e-6:
            out[-1] = (out[-1][0], s + dz / 2, c)
        else:
            out.append((s - dz / 2, s + dz / 2, c))
    return out


def predict(project, bid, method, interp=None, constraints=None):
    """Log predicted at borehole ``bid`` from the other boreholes."""
    bh = project.borehole(bid)
    x, y = float(bh.x), float(bh.y)
    rest = _subset(project, bid)
    if method.startswith("horizons"):
        from .horizons import predict_log

        if method == "horizons_custom":
            return predict_log(rest, x, y, interp or "idw", constraints=constraints)
        return predict_log(rest, x, y, "kriging" if method.endswith("kriging") else "idw")
    others = [(float(b.x), float(b.y), log) for b in rest if pd.notna(b.x) and (log := _log(b))]
    if method == "nearest":
        return min(others, key=lambda o: np.hypot(o[0] - x, o[1] - y))[2]
    return _voxel_log(others, x, y)


def _codes_at(log, depths):
    out = np.full(len(depths), "", dtype=object)
    for t, b, c in log:
        out[(depths >= t) & (depths < b)] = c
    return out


def _occurrences(log, code):
    """(top, bottom) of every separate occurrence of a unit."""
    occ = []
    for t, b, c in log:
        if c != code:
            continue
        if occ and abs(occ[-1][1] - t) < 1e-6:
            occ[-1] = (occ[-1][0], b)
        else:
            occ.append((t, b))
    return occ


def score(actual, pred, codes, dz: float = 0.25):
    """Compare a predicted log with the real one, over the drilled depth."""
    depth = actual[-1][1]
    d = np.arange(dz / 2, depth, dz)
    a, p = _codes_at(actual, d), _codes_at(pred, d)
    logged = a != ""  # intervals never logged cannot be scored
    row = {"depth_m": depth, "match_pct": 100 * float((a == p)[logged].mean()) if logged.any() else np.nan}
    per = []
    for c in codes:
        ao = _occurrences(actual, c)
        po = [o for o in _occurrences(pred, c) if o[0] < depth]
        hits, top_err = 0, []
        for t, b in ao:
            ov = [q for q in po if q[0] < b and q[1] > t]
            if not ov:
                continue
            hits += 1
            top_err.append(min(abs(q[0] - t) for q in ov))
        false = sum(1 for t, b in po if not any(t < bb and b > tt for tt, bb in ao))
        per.append({"code": c, "occurrences": len(ao), "detected": hits, "false_alarms": false,
                    "top_error_m": float(np.mean(top_err)) if top_err else np.nan,
                    "thickness_obs_m": float((a == c).sum() * dz),
                    "thickness_pred_m": float((p == c).sum() * dz)})
    return row, per


def cross_validate(project, methods=("horizons_idw", "horizons_kriging", "voxel", "nearest"), progress=None,
                   interp=None, constraints=None):
    """Leave-one-out scores: (one row per hole and method, one row per hole, method and unit)."""
    holes = [bh for bh in project if pd.notna(bh.x) and pd.notna(bh.y) and _log(bh)]
    if len(holes) < 4:
        raise ValueError("Cross-validation needs at least four boreholes with coordinates and lithology")
    codes = list(dict.fromkeys(c for bh in holes for _, _, c in _log(bh)))
    xy = np.array([[bh.x, bh.y] for bh in holes], float)
    rows, units_rows, errors = [], [], []
    n = len(holes) * len(methods)
    for i, bh in enumerate(holes):
        d = np.hypot(*(xy - xy[i]).T)
        d[i] = np.inf
        actual = _log(bh)
        for j, m in enumerate(methods):
            if progress:
                progress(i * len(methods) + j, n)
            try:
                pred = predict(project, bh.id, m, interp, constraints)
            except Exception as e:  # noqa: BLE001 - scored as no prediction, and reported below
                pred = []
                errors.append(f"{bh.id}, {METHODS.get(m, m)}: {e}")
            r, per = score(actual, pred, codes)
            rows.append({"borehole_id": bh.id, "x": bh.x, "y": bh.y, "method": m,
                         "nearest_hole_m": float(d.min()), **r})
            units_rows += [{"borehole_id": bh.id, "method": m, **u} for u in per]
    per_hole = pd.DataFrame(rows)
    per_hole.attrs["errors"] = errors
    return per_hole, pd.DataFrame(units_rows)


def summarise(per_hole, per_unit, legend=None):
    """Scores by method, and by unit and method."""
    s = per_hole.groupby("method").agg(
        match_mean=("match_pct", "mean"), match_median=("match_pct", "median"),
        match_p10=("match_pct", lambda v: np.nanpercentile(v, 10)),
        holes=("borehole_id", "nunique")).reset_index()
    u = per_unit.groupby(["method", "code"]).agg(
        occurrences=("occurrences", "sum"), detected=("detected", "sum"),
        false_alarms=("false_alarms", "sum"), top_mae_m=("top_error_m", "mean")).reset_index()
    u["detection_pct"] = 100 * u["detected"] / u["occurrences"].replace(0, np.nan)
    err = per_unit.assign(e=per_unit["thickness_pred_m"] - per_unit["thickness_obs_m"])
    t = err.groupby(["method", "code"]).agg(
        thickness_mae_m=("e", lambda v: float(np.mean(np.abs(v)))),
        thickness_bias_m=("e", "mean")).reset_index()
    u = u.merge(t, on=["method", "code"])
    if legend is not None:
        u.insert(2, "unit", [legend.get(c).name for c in u["code"]])
    order = {m: k for k, m in enumerate(METHODS)}
    s = s.sort_values("method", key=lambda c: c.map(order)).reset_index(drop=True)
    u = u.sort_values(["code", "method"], key=lambda c: c.map(order) if c.name == "method" else c)
    return s, u.reset_index(drop=True)


def volumes_by_method(project, boundary=None, sy=None, interp=None, constraints=None):
    """Unit volumes (million m3) from each method, and their spread."""
    from .horizons import build_horizon_model
    from .model3d import build_model

    runs = []
    if interp is not None or constraints is not None:
        runs.append(("horizons_custom", lambda: build_horizon_model(
            project, method=interp or "idw", boundary=boundary, constraints=constraints)))
    runs += [("horizons_idw", lambda: build_horizon_model(project, method="idw", boundary=boundary)),
             ("horizons_kriging", lambda: build_horizon_model(project, method="kriging", boundary=boundary)),
             ("voxel", lambda: build_model(project, boundary=boundary))]
    vols = {}
    for m, fn in runs:
        v = fn().volumes(sy or {})
        vols[m] = dict(zip(v["code"], v["volume_mcm"]))
    df = pd.DataFrame(vols)
    df.index.name = "code"
    cols = list(vols)
    df["min_mcm"] = df[cols].min(axis=1)
    df["max_mcm"] = df[cols].max(axis=1)
    df["spread_pct"] = 100 * (df["max_mcm"] - df["min_mcm"]) / df[cols].mean(axis=1)
    return df.reset_index()


def distance_grid(project, boundary=None, cell=None):
    """(x, y, distance in m to the nearest borehole), NaN outside the study area."""
    from scipy.spatial import cKDTree

    from .grid import hull_mask, make_axes

    b = project.boreholes.dropna(subset=["x", "y"])
    hx, hy = b["x"].to_numpy(float), b["y"].to_numpy(float)
    if boundary is not None:
        x0, x1, y0, y1 = boundary.bbox
        gx, gy, cell = make_axes(np.r_[hx, x0, x1], np.r_[hy, y0, y1], cell, margin=0.01, target=160)
        inside = boundary.mask(gx, gy)
    else:
        gx, gy, cell = make_axes(hx, hy, cell, target=160)
        inside = hull_mask(hx, hy, gx, gy, cell)
    X, Y = np.meshgrid(gx, gy)
    d, _ = cKDTree(np.column_stack([hx, hy])).query(np.column_stack([X.ravel(), Y.ravel()]))
    return gx, gy, np.where(inside, d.reshape(X.shape), np.nan)


@paper()
def report_figure(per_hole, summary, per_unit, dist, legend, title="", target=None, boundary=None, volumes=None):
    """One-page validation sheet: four panels and a summary."""
    import matplotlib.pyplot as plt

    ms = list(summary["method"])
    labels = [METHODS.get(m, m) for m in ms]
    palette = {"horizons_custom": "#B2182B", "horizons_idw": "#1B7837", "horizons_kriging": "#2166AC",
               "voxel": "#E08214", "nearest": "#9AA3AF"}
    colors = [palette.get(m, "#777777") for m in ms]
    tgt = target or per_unit.groupby("code")["occurrences"].sum().idxmax()
    best = summary.sort_values("match_mean").iloc[-1]["method"]
    name = legend.get(tgt).name
    fig = plt.figure(figsize=(9.8, 11.2), layout="constrained")
    grid = fig.add_gridspec(3, 2, height_ratios=(0.9, 1.15, 0.36))
    head = dict(fontsize=11, pad=6)

    ax = fig.add_subplot(grid[0, 0])
    y = np.arange(len(ms))[::-1]
    ax.barh(y, summary["match_mean"], color=colors, ec="black", lw=0.5, height=0.66)
    ax.plot(summary["match_p10"], y, ls="", marker="|", ms=16, mew=2, color="black", label="Worst tenth of the boreholes")
    for k, v in zip(y, summary["match_mean"]):
        ax.text(101.5, k, f"{v:.0f} %", va="center", fontsize=9.5, fontweight="bold")
    ax.set_yticks(y, [lb.replace(" · ", "\n").replace(" (", "\n(") for lb in labels], fontsize=8.5)
    ax.set_xlim(0, 100)
    ax.set_xlabel("Depth predicted correctly (%)")
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.17), frameon=False, fontsize=8.5)
    ax.set_title("(a) Lithology match by method", **head)

    ax = fig.add_subplot(grid[0, 1])
    pu = per_unit[per_unit["code"] == tgt].set_index("method").reindex(ms)
    x = np.arange(len(ms))
    ax.bar(x, pu["detection_pct"], 0.62, color=colors, ec="black", lw=0.5)
    for k, (d, e) in enumerate(zip(pu["detection_pct"], pu["top_mae_m"])):
        if np.isfinite(d):
            ax.text(k, d + 2, f"{d:.0f} %" + (f"\ntop off {e:.1f} m" if np.isfinite(e) else ""), ha="center", va="bottom",
                    fontsize=8.5)
    ax.set_xticks(x, [lb.split(" (")[0].replace(" · ", "\n").replace("Nearest b", "Nearest\nb") for lb in labels], fontsize=8.5)
    ax.set_ylim(0, 128)
    ax.set_yticks(range(0, 101, 20))
    ax.set_ylabel("Occurrences found at a hidden borehole (%)")
    ax.set_title(f"(b) {name}", **head)

    ph = per_hole[per_hole["method"] == best]
    ax = fig.add_subplot(grid[1, 0])
    if boundary is not None:
        ax.add_patch(boundary.patch(ax, facecolor="none", edgecolor="black", lw=1))
    sc = ax.scatter(ph["x"], ph["y"], c=ph["match_pct"], cmap="RdYlGn", vmin=0, vmax=100, s=60, edgecolor="black",
                    lw=0.6, zorder=3)
    if len(ph) <= 60:
        for _, r in ph.iterrows():
            ax.annotate(f"{r['borehole_id']}\n{r['match_pct']:.0f}", (r["x"], r["y"]), xytext=(6, 0),
                        textcoords="offset points", fontsize=7, va="center", path_effects=halo())
    ax.margins(0.14)
    cb = fig.colorbar(sc, ax=ax, location="bottom", shrink=0.8, pad=0.02)
    cb.set_label("Depth predicted correctly (%)")
    ax.set_title("(c) Accuracy at each borehole: " + METHODS.get(best, best).replace(" · ", ", ").split(" (")[0], **head)

    ax2 = fig.add_subplot(grid[1, 1])
    gx, gy, d = dist
    km = np.nanmax(d) >= 1000
    im = ax2.imshow(d / (1000 if km else 1), origin="lower", extent=(gx[0], gx[-1], gy[0], gy[-1]), cmap="YlOrRd")
    b = per_hole.drop_duplicates("borehole_id")
    ax2.scatter(b["x"], b["y"], s=14, c="#2166AC", edgecolor="white", lw=0.5)
    if boundary is not None:
        ax2.add_patch(boundary.patch(ax2, facecolor="none", edgecolor="black", lw=0.8))
    cb = fig.colorbar(im, ax=ax2, location="bottom", shrink=0.8, pad=0.02)
    cb.set_label(f"Distance to the nearest borehole ({'km' if km else 'm'})")
    ax2.set_title("(d) Data support", **head)
    for a in (ax, ax2):
        a.set_aspect("equal")
        a.ticklabel_format(useOffset=False, style="plain")
        a.locator_params(nbins=4)
        a.tick_params(labelsize=7.5)

    ax = fig.add_subplot(grid[2, :])
    ax.set_axis_off()
    s = summary.set_index("method")
    ut = per_unit[per_unit["code"] == tgt].set_index("method")
    best_t = ut["detection_pct"].idxmax() if ut["detection_pct"].notna().any() else best
    dd = d[np.isfinite(d)]
    plain = lambda m: METHODS.get(m, m).replace(" · ", ", ").split(" (")[0]  # noqa: E731
    lines = [f"Best overall: {plain(best)}, {s.loc[best, 'match_mean']:.0f} % of the drilled depth predicted correctly"
             + (f" (copying the nearest borehole gives {s.loc['nearest', 'match_mean']:.0f} %)." if "nearest" in s.index
                and best != "nearest" else "."),
             f"{name}: {plain(best_t)} finds {ut.loc[best_t, 'detection_pct']:.0f} % of its occurrences, with the top off "
             f"by {ut.loc[best_t, 'top_mae_m']:.1f} m on average.",
             f"{100 * (dd <= 1000).mean():.0f} % of the area lies within 1 km of a borehole and "
             f"{100 * (dd > 2000).mean():.0f} % is more than 2 km away, where the model is less reliable than these scores."]
    if volumes is not None and tgt in set(volumes["code"]):
        v = volumes.set_index("code").loc[tgt]
        lines.insert(2, f"{name} volume across the methods: {v['min_mcm']:,.0f} to {v['max_mcm']:,.0f} MCM "
                        f"(spread {v['spread_pct']:.0f} %).")
    n = per_hole["borehole_id"].nunique()
    ax.text(0.01, 0.98, f"Each of the {n} boreholes was hidden in turn and predicted from the others.\n"
            + "\n".join(lines), va="top", fontsize=10, linespacing=1.6, transform=ax.transAxes)
    fig.suptitle(f"Model validation{': ' + title if title else ''}", fontsize=13, fontweight="bold", color=NAVY)
    return fig


def validation_report(project, out, methods=None, boundary=None, target=None, title="", volumes=True,
                      progress=None, interp=None, constraints=None):
    """Run the cross-validation and write the CSV tables and the validation sheet (PDF, PNG)."""
    import matplotlib.pyplot as plt

    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    if methods is None:
        custom = interp is not None or constraints is not None
        methods = tuple(m for m in METHODS if m != "horizons_custom" or custom)
    per_hole, per_unit = cross_validate(project, methods, progress, interp, constraints)
    summary, units_tab = summarise(per_hole, per_unit, project.legend)
    dist = distance_grid(project, boundary)
    per_hole.to_csv(out / "crossval_per_borehole.csv", index=False)
    per_unit.to_csv(out / "crossval_per_unit_per_borehole.csv", index=False)
    summary.to_csv(out / "crossval_summary.csv", index=False)
    units_tab.to_csv(out / "crossval_per_unit.csv", index=False)
    files = [out / f for f in ("crossval_summary.csv", "crossval_per_unit.csv", "crossval_per_borehole.csv")]
    vol = None
    if volumes:
        vol = volumes_by_method(project, boundary, interp=interp, constraints=constraints)
        vol.insert(1, "unit", [project.legend.get(c).name for c in vol["code"]])
        vol.to_csv(out / "volumes_by_method.csv", index=False)
        files.append(out / "volumes_by_method.csv")
    fig = report_figure(per_hole, summary, units_tab, dist, project.legend, title, target, boundary, vol)
    for ext in ("pdf", "png"):
        fig.savefig(out / f"validation.{ext}", dpi=700)
        files.append(out / f"validation.{ext}")
    plt.close(fig)
    return {"summary": summary, "per_unit": units_tab, "per_hole": per_hole, "volumes": vol, "files": files}
