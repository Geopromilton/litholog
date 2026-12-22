"""Command line: ``litholog template | validate | convert | striplog | section | fence | map | model | dxf | kmz | piper | stiff | openhydro | legend | app | studio``."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="litholog", description="Open-source borehole logs.")
    p.add_argument("--version", action="version", version=f"litholog {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True)

    t = sub.add_parser("template", help="write an input Excel workbook to fill in")
    t.add_argument("file", nargs="?", default="litholog_input.xlsx")
    t.add_argument("--empty", action="store_true", help="no example rows")

    v = sub.add_parser("validate", help="check a workbook / CSV folder for data errors")
    v.add_argument("data")
    v.add_argument("-l", "--legend", help="legend file (CSV/Excel: Code, Name, Color, Pattern)")

    c = sub.add_parser("convert", help="convert GMS borehole text (or any input) to a LithoLog workbook")
    c.add_argument("data")
    c.add_argument("out", nargs="?", help="output .xlsx (default: <input>.xlsx)")
    c.add_argument("-l", "--legend", help="legend file for material IDs / codes")

    s = sub.add_parser("striplog", help="draw strip logs for every (or selected) borehole")
    s.add_argument("data", help="Excel workbook, folder of CSV files, AGS4 file (.ags), or GMS borehole .txt")
    s.add_argument("-l", "--legend", help="legend file (CSV/Excel: Code, Name, Color, Pattern)")
    s.add_argument("-o", "--out", default="striplogs", help="output folder (default: striplogs)")
    s.add_argument("-b", "--boreholes", nargs="+", help="only these borehole IDs")
    s.add_argument("-f", "--format", default="pdf", choices=["pdf", "png", "svg"])
    s.add_argument("-m", "--metres-per-page", type=float, default=None,
                   help="split long holes into pages of this many metres (default: whole hole on one page)")
    s.add_argument("--title", default=None, help="project name printed in the header")
    s.add_argument("--no-combined", action="store_true", help="skip the all-boreholes PDF")

    sc = sub.add_parser("section", help="draw geological cross-sections through boreholes")
    sc.add_argument("data")
    sc.add_argument("-b", "--boreholes", nargs="+", help="boreholes in order along the section")
    sc.add_argument("--line", nargs="+", metavar="X,Y", help="section line vertices, e.g. 778000,943000 790000,935000")
    sc.add_argument("--buffer", type=float, default=500.0, help="include holes within this distance of --line (m)")
    sc.add_argument("-s", "--sections", help="CSV/Excel of sections: Section + Borehole ID (in order), or Section + X + Y")
    sc.add_argument("-n", "--name", default="A-A'", help="section name (default A-A')")
    sc.add_argument("-o", "--out", default="sections", help="output folder (default: sections)")
    sc.add_argument("-f", "--format", default="pdf", choices=["pdf", "png", "svg"])
    sc.add_argument("--ve", type=float, help="vertical exaggeration (default: fit the page)")
    sc.add_argument("--page", default="A3", choices=["A3", "A4"])
    sc.add_argument("--datum", default="elevation", choices=["elevation", "depth"],
                    help="hang holes by elevation (default) or from a flat ground surface")
    sc.add_argument("--title", help="project name printed in the title bar")
    sc.add_argument("-l", "--legend", help="legend file (CSV/Excel)")

    fe = sub.add_parser("fence", help="draw a 3D fence diagram")
    fe.add_argument("data")
    fe.add_argument("-b", "--boreholes", nargs="+", help="only these boreholes (default: all)")
    fe.add_argument("--network", default="mst", choices=["mst", "delaunay", "sections"],
                    help="how holes are joined: mst (default), delaunay, or the lines in --sections")
    fe.add_argument("-s", "--sections", help="sections file (used with --network sections)")
    fe.add_argument("-o", "--out", default="fence.pdf", help="output file (pdf/png/svg)")
    fe.add_argument("--ve", type=float, help="vertical exaggeration")
    fe.add_argument("--azim", type=float, default=-60, help="view direction in degrees (default -60)")
    fe.add_argument("--elev", type=float, default=28, help="view height in degrees (default 28)")
    fe.add_argument("--views", type=int, help="save N views around the model instead of one")
    fe.add_argument("--datum", default="elevation", choices=["elevation", "depth"])
    fe.add_argument("--title", help="project name")
    fe.add_argument("-l", "--legend", help="legend file (CSV/Excel)")

    mp = sub.add_parser("map", help="contour maps: ground, top/base/depth/thickness of a unit, water table")
    mp.add_argument("data")
    mp.add_argument("-a", "--attributes", nargs="+", required=True, metavar="ATTR",
                    help="ground, top:CODE, base:CODE, depth:CODE, thickness:CODE, water, dtw, total_depth")
    mp.add_argument("-m", "--method", default="idw", choices=["idw", "linear", "kriging"])
    mp.add_argument("--cell", type=float, help="grid cell size in m (default: ~150 cells across)")
    mp.add_argument("--no-mask", action="store_true", help="grid the full rectangle, not just the borehole area")
    mp.add_argument("--boundary", help="study-area polygon shapefile (.shp) to clip the maps to")
    mp.add_argument("--crs", help="coordinate system of the borehole X/Y, e.g. EPSG:32643 "
                                  "(default: match the boundary automatically)")
    mp.add_argument("-o", "--out", default="maps", help="output folder (default: maps)")
    mp.add_argument("-f", "--format", default="pdf", choices=["pdf", "png", "svg"])
    mp.add_argument("--page", default="A3", choices=["A3", "A4"])
    mp.add_argument("--title", help="project name")
    mp.add_argument("-l", "--legend", help="legend file (CSV/Excel)")

    md = sub.add_parser("model", help="3D lithology block model, volumes and groundwater storage")
    md.add_argument("data")
    md.add_argument("--cell", type=float, help="horizontal voxel size (m)")
    md.add_argument("--dz", type=float, help="vertical voxel size (m)")
    md.add_argument("--datum", default="depth", choices=["depth", "elevation"],
                    help="correlate at equal depth below ground (default; weathered/fractured "
                         "hard-rock aquifers) or equal elevation (flat-lying sediments)")
    md.add_argument("--only", nargs="+", metavar="CODE", help="also draw these units on their own")
    md.add_argument("--sy", nargs="+", metavar="CODE=SY", help="specific yield per unit, e.g. 4=0.015")
    md.add_argument("--boundary", help="study-area polygon shapefile (.shp) to clip the model to")
    md.add_argument("--crs", help="coordinate system of the borehole X/Y, e.g. EPSG:32643")
    md.add_argument("--ve", type=float, help="vertical exaggeration")
    md.add_argument("--azim", type=float, default=-60)
    md.add_argument("--elev", type=float, default=30)
    md.add_argument("--style", default="smooth", choices=["smooth", "blocks", "both"],
                    help="smooth solids (interactive HTML + standard views; default), voxel blocks, or both")
    md.add_argument("--views", nargs="+", metavar="VIEW",
                    help="views for smooth solids: oblique_sw oblique_se oblique_ne oblique_nw top front "
                         "back left right (default: all main views)")
    md.add_argument("--cutaway", default="sw", choices=["sw", "se", "ne", "nw", "none"],
                    help="quadrant removed in oblique views of the smooth model (default sw)")
    md.add_argument("-o", "--out", default="model", help="output folder (default: model)")
    md.add_argument("-f", "--format", default="pdf", choices=["pdf", "png", "svg"])
    md.add_argument("--title", help="project name")
    md.add_argument("-l", "--legend", help="legend file (CSV/Excel)")

    dx = sub.add_parser("dxf", help="export 3D boreholes and collars to AutoCAD DXF (R12)")
    dx.add_argument("data")
    dx.add_argument("-o", "--out", default="boreholes.dxf")
    dx.add_argument("-l", "--legend", help="legend file (CSV/Excel)")

    kz = sub.add_parser("kmz", help="export 3D lithology tubes to a Google Earth KMZ")
    kz.add_argument("data")
    kz.add_argument("-o", "--out", default="boreholes.kmz")
    kz.add_argument("--crs", help="CRS of the borehole X/Y, e.g. EPSG:32643 (guessed for UTM if omitted)")
    kz.add_argument("-l", "--legend", help="legend file (CSV/Excel)")

    pp = sub.add_parser("piper", help="Piper trilinear diagram from the WaterQuality sheet")
    pp.add_argument("data")
    pp.add_argument("-o", "--out", default="piper.png")
    pp.add_argument("-l", "--legend", help="legend file (CSV/Excel)")

    st = sub.add_parser("stiff", help="Stiff diagram for one water sample (default: the first)")
    st.add_argument("data")
    st.add_argument("-b", "--borehole", help="borehole ID of the sample")
    st.add_argument("-o", "--out", default="stiff.png")
    st.add_argument("-l", "--legend", help="legend file (CSV/Excel)")

    ch = sub.add_parser("chemistry", help="all hydrochemistry figures and results: Piper, Durov, Gibbs, EWQI, saturation ...")
    ch.add_argument("data", help="workbook with a WaterQuality sheet, or a table of samples (CSV/Excel)")
    ch.add_argument("-o", "--out", default="chemistry", help="output folder")
    ch.add_argument("--by", help="column to colour the points by, e.g. aquifer or year")
    ch.add_argument("--dpi", type=int, default=700)
    ch.add_argument("-f", "--format", default="png", choices=["png", "tif", "pdf", "svg"])

    gr = sub.add_parser("grades", help="block model of the Assays sheet, with grade-tonnage, swath plots and variogram")
    gr.add_argument("data")
    gr.add_argument("-e", "--elements", help="grade columns, comma separated (default: the first)")
    gr.add_argument("-m", "--method", default="ok", choices=["ok", "idw", "nn"],
                    help="ordinary kriging, inverse distance or nearest neighbour")
    gr.add_argument("--cell", type=float, default=50.0, help="block size in plan (m)")
    gr.add_argument("--dz", type=float, default=5.0, help="block height (m)")
    gr.add_argument("--composite", type=float, default=1.0, help="composite length (m)")
    gr.add_argument("--density", type=float, default=2.7, help="bulk density (t/m3)")
    gr.add_argument("--dem", help="ground surface (GeoTIFF, .asc or .hgt)")
    gr.add_argument("--pit", nargs=3, type=float, metavar=("PRICE", "MINING", "PROCESSING"),
                    help="ultimate pit of the first grade: price per tonne of metal (per gram for g/t), mining and "
                         "processing cost per tonne")
    gr.add_argument("--recovery", type=float, default=0.9)
    gr.add_argument("--slope", type=float, default=45.0, help="overall pit slope (degrees)")
    gr.add_argument("-o", "--out", default="grades", help="output folder")

    we = sub.add_parser("well", help="well-construction diagram from the Construction sheet")
    we.add_argument("data")
    we.add_argument("-b", "--borehole", help="one borehole (default: every well)")
    we.add_argument("-o", "--out", default="wells", help="output folder")
    we.add_argument("-f", "--format", default="pdf", choices=["pdf", "png", "svg"])

    sv = sub.add_parser("survey", help="drillhole paths by minimum curvature: table and figure")
    sv.add_argument("data")
    sv.add_argument("-o", "--out", default="survey", help="output folder")

    oh = sub.add_parser("openhydro", help="export layers and observation wells as OpenHydro Studio import files")
    oh.add_argument("data")
    oh.add_argument("-o", "--out", default="openhydro_import")
    oh.add_argument("--layers", help='group lithology codes into model layers, e.g. "Soil=SOIL;Weathered=CLAY,SAND;Rock=LST,GRN"')
    oh.add_argument("--level", default="latest", choices=["latest", "mean", "min", "max"],
                    help="which depth to water to export for each borehole")
    oh.add_argument("-l", "--legend", help="legend file (CSV/Excel)")

    sub.add_parser("studio", help="open the desktop studio (needs: pip install \"litholog[gui]\")")

    ap = sub.add_parser("app", help="open the LithoLog browser app")
    ap.add_argument("--port", type=int, default=8501)
    ap.add_argument("--no-browser", action="store_true", help="do not open a browser window")

    lg = sub.add_parser("legend", help="print the lithology codes, or draw them to a file")
    lg.add_argument("data", nargs="?", help="workbook with a custom Legend sheet (optional)")
    lg.add_argument("-o", "--out", help="save a legend chart (pdf/png/svg)")

    a = p.parse_args(argv)
    return {"template": _template, "validate": _validate, "striplog": _striplog,
            "legend": _legend, "convert": _convert, "section": _section, "fence": _fence,
            "map": _map, "model": _model, "app": _app, "dxf": _dxf, "kmz": _kmz,
            "piper": _piper, "stiff": _stiff, "studio": _studio, "openhydro": _openhydro,
            "chemistry": _chemistry, "grades": _grades, "well": _well, "survey": _survey}[a.cmd](a)

def _template(a):
    from .io import write_template

    path = write_template(a.file, example=not a.empty)
    print(f"Wrote {path}. Fill it in, then run:  litholog striplog {path}")
    return 0


def _report(project):
    from .validate import validate

    issues = validate(project)
    for i in issues:
        print(i)
    n_err = sum(i.level == "error" for i in issues)
    print(f"{len(project.ids)} borehole(s) checked: {n_err} error(s), {len(issues) - n_err} warning(s)")
    return n_err


def _validate(a):
    from .io import load_project

    return 1 if _report(load_project(a.data, legend=a.legend)) else 0


def _convert(a):
    from .io import load_project, write_project

    project = load_project(a.data, legend=a.legend)
    out = Path(a.out) if a.out else Path(a.data).with_suffix(".xlsx")
    write_project(project, out)
    print(f"Wrote {out}: {len(project.ids)} borehole(s), {len(project.lithology)} lithology interval(s)")
    return 0


def _striplog(a):
    import matplotlib.pyplot as plt
    from matplotlib.backends.backend_pdf import PdfPages

    from .io import load_project
    from .striplog import Style, save_striplog, striplog_pages

    project = load_project(a.data, legend=a.legend)
    _report(project)
    style = Style(project_name=a.title or project.name)
    ids = a.boreholes or project.ids
    missing = [b for b in ids if b not in project.ids]
    if missing:
        print(f"Unknown borehole ID(s): {', '.join(missing)}", file=sys.stderr)
        return 2
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    for bid in ids:
        files = save_striplog(project.borehole(bid), project.legend, out / f"{_safe(bid)}.{a.format}",
                              style, a.metres_per_page)
        print("  " + ", ".join(str(f) for f in files))
    if len(ids) > 1 and not a.no_combined:
        combined = out / "all_boreholes.pdf"
        with PdfPages(combined) as pdf:
            for bid in ids:
                for fig in striplog_pages(project.borehole(bid), project.legend, style, a.metres_per_page):
                    pdf.savefig(fig)
                    plt.close(fig)
        print(f"  {combined}")
    return 0


def _legend(a):
    from .io import load_project
    from .patterns import Legend

    legend = load_project(a.data).legend if a.data else Legend()
    if not a.out:
        for t in legend:
            print(f"{t.code:8} {t.name:32} {t.color:9} {t.pattern:22} {t.group}")
        return 0
    from .chart import legend_chart

    legend_chart(legend, a.out)
    print(f"Wrote {a.out}")
    return 0


def _read_sections(project, path, buffer):
    """Sections file -> list of SectionLine (by borehole order, or by X/Y vertices)."""
    import pandas as pd

    from .io import _clean_id, normalize
    from .section import along_line, through_boreholes

    p = Path(path)
    df = pd.read_excel(p) if p.suffix.lower() in (".xlsx", ".xls") else pd.read_csv(p, sep=None, engine="python")
    df.columns = [normalize(c) for c in df.columns]
    df = df.rename(columns={"name": "section", "section_name": "section", "line": "section",
                            "borehole": "borehole_id", "bh": "borehole_id", "well": "borehole_id",
                            "hole_id": "borehole_id", "easting": "x", "northing": "y"})
    if "section" not in df.columns:
        raise ValueError(f"{p.name}: needs a 'Section' column")
    lines = []
    for name, g in df.groupby("section", sort=False):
        name = str(name)
        if "borehole_id" in g.columns and g["borehole_id"].notna().any():
            lines.append(through_boreholes(project, [_clean_id(v) for v in g["borehole_id"].dropna()], name))
        else:
            buf = float(g["buffer"].dropna().iloc[0]) if "buffer" in g.columns and g["buffer"].notna().any() else buffer
            lines.append(along_line(project, list(zip(g["x"], g["y"])), buf, name))
    return lines


def _section(a):
    import matplotlib.pyplot as plt
    from matplotlib.backends.backend_pdf import PdfPages

    from .io import load_project
    from .section import along_line, save_section, section_figure, through_boreholes

    project = load_project(a.data, legend=a.legend)
    if a.sections:
        lines = _read_sections(project, a.sections, a.buffer)
    elif a.boreholes:
        lines = [through_boreholes(project, a.boreholes, a.name)]
    elif a.line:
        verts = [tuple(float(v) for v in pt.split(",")) for pt in a.line]
        lines = [along_line(project, verts, a.buffer, a.name)]
    else:
        print("Give the section as -b BH1 BH2 ..., --line X,Y X,Y ..., or -s sections.csv", file=sys.stderr)
        return 2
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    kw = dict(ve=a.ve, page=a.page, title=a.title or project.name, datum=a.datum)
    for line in lines:
        path = save_section(project, line, out / f"section_{_safe(line.name)}.{a.format}", **kw)
        print(f"  {path}  ({len(line.stations)} boreholes, {line.length:,.0f} m)")
    if len(lines) > 1:
        combined = out / "all_sections.pdf"
        with PdfPages(combined) as pdf:
            for line in lines:
                fig = section_figure(project, line, **kw)
                pdf.savefig(fig)
                plt.close(fig)
        print(f"  {combined}")
    return 0


def _fence(a):
    from .fence import network_edges, save_fence
    from .io import load_project

    project = load_project(a.data, legend=a.legend)
    if a.network == "sections":
        if not a.sections:
            print("--network sections needs -s sections.csv", file=sys.stderr)
            return 2
        edges = []
        for line in _read_sections(project, a.sections, 500.0):
            ids = [st.id for st in line.stations]
            edges += list(zip(ids[:-1], ids[1:]))
    else:
        edges = network_edges(project, a.boreholes, a.network)
    views = None
    if a.views:
        views = [a.azim + k * 360.0 / a.views for k in range(a.views)]
    files = save_fence(project, edges, a.out, views=views, ve=a.ve, azim=a.azim, elev=a.elev,
                       title=a.title or project.name, datum=a.datum)
    for f in files:
        print(f"  {f}  ({len(edges)} panels)")
    return 0


def _map(a):
    from .grid import attribute_label, grid_attribute, write_ascii_grid
    from .io import load_project
    from .maps import save_map

    project = load_project(a.data, legend=a.legend)
    boundary = _boundary(a, project)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    for attr in a.attributes:
        grid, vals = grid_attribute(project, attr, a.method, a.cell, mask="none" if a.no_mask else "hull",
                                    boundary=boundary)
        stem = out / _safe(attr.replace(":", "_"))
        save_map(grid, vals, attr, stem.with_suffix(f".{a.format}"), legend=project.legend, method=a.method,
                 title=a.title or project.name, page=a.page, all_xy=project.boreholes)
        write_ascii_grid(grid, stem.with_suffix(".asc"))
        vals.to_csv(stem.with_name(stem.name + "_values.csv"), index=False)
        name, unit = attribute_label(attr, project.legend)
        extra = ""
        if attr.startswith("thickness"):
            import numpy as np

            vol = float(np.nansum(np.where(grid.valid, grid.z, np.nan))) * grid.cell ** 2
            extra = f", isopach volume {vol / 1e6:,.1f} MCM"
        print(f"  {stem.with_suffix('.' + a.format)}  ({name}, {vals['value'].notna().sum()} holes{extra})")
    print(f"  grids (.asc, open in QGIS/ArcGIS/Surfer) and values (.csv) in {out}")
    return 0


def _model(a):
    from .io import load_project
    from .model3d import build_model, model_view, slices_figure, write_vtk

    project = load_project(a.data, legend=a.legend)
    sy = {}
    for item in a.sy or []:
        code, _, val = item.partition("=")
        sy[code.strip().upper()] = float(val)
    boundary = _boundary(a, project)
    model = build_model(project, a.cell, a.dz, datum=a.datum, boundary=boundary)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    kw = dict(title=a.title or project.name, sy=sy, ve=a.ve, azim=a.azim, elev=a.elev)
    files = []
    if a.style in ("smooth", "both"):
        from .solid import export_solids

        cut = None if a.cutaway == "none" else a.cutaway
        files += export_solids(model, project.legend, out, views=a.views, cutaway=cut, ve=a.ve,
                               title=kw["title"], sy=sy)
        for code in a.only or []:
            files += export_solids(model, project.legend, out, views=a.views or ["oblique_sw", "top"],
                                   ve=a.ve, title=kw["title"], sy=sy, only=[code.upper()], sheet=False)
    if a.style in ("blocks", "both"):
        files.append(model_view(model, project.legend, out / f"block_model.{a.format}", **kw))
        for code in a.only or []:
            files.append(model_view(model, project.legend, out / f"block_model_{_safe(code)}.{a.format}",
                                    only=[code.upper()], **kw))
    files.append(slices_figure(model, project.legend, out / f"slices.{a.format}", title=kw["title"]))
    vols = model.volumes(sy)
    vols.insert(1, "name", [project.legend.get(c).name for c in vols["code"]])
    vols.to_csv(out / "volumes.csv", index=False)
    files += [out / "volumes.csv", write_vtk(model, out / "model.vtk")]
    nz, ny, nx = model.lith.shape
    print(f"Model {nx} x {ny} x {nz} voxels ({model.cell:g} x {model.cell:g} x {model.dz:g} m), datum: {a.datum}")
    if boundary is not None:
        area = (model.lith >= 0).any(0).sum() * model.cell ** 2 / 1e6
        print(f"Clipped to {boundary.name}: polygon {boundary.area / 1e6:,.1f} km², model {area:,.1f} km²"
              + (f"; {100 * (1 - model.coverage):.0f} % beyond the boreholes (extrapolated)"
                 if model.coverage is not None else ""))
    cols = ["code", "name", "volume_mcm", "percent"] + (["specific_yield", "storage_mcm"] if sy else [])
    print(vols[cols].round({"volume_mcm": 1, "percent": 1, "storage_mcm": 2}).to_string(index=False))
    for f in files:
        print(f"  {f}")
    return 0


def _boundary(a, project):
    """Load --boundary (reprojected to the boreholes' system), reporting what was done."""
    if not getattr(a, "boundary", None):
        return None
    from .boundary import load_boundary

    b = project.boreholes.dropna(subset=["x", "y"])
    near = (b["x"].min(), b["x"].max(), b["y"].min(), b["y"].max()) if len(b) else None
    boundary = load_boundary(a.boundary, crs=a.crs, near=near)
    if boundary.crs_note:
        print(f"Boundary: {boundary.crs_note}")
    if len(b):
        out = b[~boundary.contains(b[["x", "y"]].to_numpy(float))]
        if len(out):
            print(f"Note: {len(out)} borehole(s) lie outside the boundary: {', '.join(out['borehole_id'])}")
    return boundary


def _app(a):
    import subprocess

    try:
        import streamlit  # noqa: F401
    except ImportError:
        print("The app needs Streamlit:  pip install \"litholog[app]\"  (or pip install streamlit)",
              file=sys.stderr)
        return 2
    script = Path(__file__).with_name("app.py")
    cmd = [sys.executable, "-m", "streamlit", "run", str(script), "--server.port", str(a.port),
           "--browser.gatherUsageStats", "false"]
    if a.no_browser:
        cmd += ["--server.headless", "true"]
    print(f"LithoLog app: http://localhost:{a.port}  (Ctrl+C to stop)")
    return subprocess.call(cmd)


def _dxf(a):
    from .dxf import export_boreholes_dxf
    from .io import load_project

    project = load_project(a.data, legend=a.legend)
    out = export_boreholes_dxf(project, a.out, project.legend)
    print(f"Wrote {out}: {len(project.ids)} borehole(s)")
    return 0


def _kmz(a):
    from .io import load_project
    from .kmz import export_kmz

    project = load_project(a.data, legend=a.legend)
    out = export_kmz(project, a.out, crs=a.crs, legend=project.legend)
    print(f"Wrote {out}: {len(project.ids)} borehole(s)")
    return 0


def _piper(a):
    from .hydrochem import save_piper
    from .io import load_project

    project = load_project(a.data, legend=a.legend)
    try:
        out = save_piper(project, a.out)
    except ValueError as e:
        print(e, file=sys.stderr)
        return 2
    print(f"Wrote {out}")
    return 0


def _stiff(a):
    import matplotlib.pyplot as plt

    from .hydrochem import stiff_figure
    from .io import load_project

    project = load_project(a.data, legend=a.legend)
    wq = project.water_quality
    if not len(wq):
        print("Project has no water quality data", file=sys.stderr)
        return 2
    if a.borehole:
        wq = wq[wq["borehole_id"] == a.borehole]
        if wq.empty:
            print(f"No water sample for borehole '{a.borehole}'", file=sys.stderr)
            return 2
    row = wq.iloc[0]
    fig = stiff_figure(row, title=f"Stiff diagram: {row.get('borehole_id', '')}")
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, dpi=200, bbox_inches="tight")
    plt.close(fig)
    print(f"Wrote {out}")
    return 0


def _keep(fig, path, dpi=300):
    import matplotlib.pyplot as plt

    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=dpi, facecolor="white")
    plt.close(fig)
    print(f"Wrote {path}")


def _chemistry(a):
    from . import chemplots as cp
    from . import hydrochem as hc
    from .io import load_project

    title, df = Path(a.data).stem, None
    try:
        project = load_project(a.data)
        title, df = project.name, project.water_quality
    except ValueError:
        pass  # a plain table of samples
    if df is None or not len(df):
        df = hc.load_chemistry(a.data)
    df = hc.with_year(df)
    if a.by and a.by not in df:
        print(f"No column '{a.by}' (there are: {', '.join(map(str, df.columns))})", file=sys.stderr)
        return 2
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    for name in cp.DIAGRAMS:
        try:
            fig = cp.draw(name, df, by=a.by, title=f"{name}: {title}" if name == "Piper" else None)
        except ValueError as e:
            print(f"  {name}: not drawn, {e}")
            continue
        _keep(fig, out / f"{_safe(name.split(' (')[0].lower())}.{a.format}", a.dpi)
    hc.analyse(df).to_csv(out / "results.csv", index=False)
    print(f"Wrote {out / 'results.csv'}")
    return 0


def _grades(a):
    from . import gradeplots as gp
    from .geostat import auto_variogram
    from .grade_model import assay_composites, build_grade_model, ground_surface
    from .io import load_project

    project = load_project(a.data)
    if not project.grade_columns:
        print("This project has no assays (Assays sheet)", file=sys.stderr)
        return 2
    el = [e.strip() for e in a.elements.split(",")] if a.elements else project.grade_columns[:1]
    dem = None
    if a.dem:
        from .dem import load_dem

        dem = load_dem(a.dem)
    out = Path(a.out)
    try:
        vgs = None
        if a.method == "ok":
            c = assay_composites(project, el, a.composite)
            vgs = {e: auto_variogram(c[["x", "y", "z"]].to_numpy(float), c[e].to_numpy(float), c["borehole_id"].to_numpy())[0]
                   for e in el}
        gm = build_grade_model(project, el, cell=a.cell, dz=a.dz, method=a.method, composite_len=a.composite,
                               default_density=a.density, variograms=vgs, dem=dem)
    except (ValueError, KeyError) as e:
        print(e, file=sys.stderr)
        return 2
    out.mkdir(parents=True, exist_ok=True)
    print(f"{int(gm.mask.sum()):,} blocks from {len(gm.composites):,} composites")
    print(f"Wrote {gm.write_csv(out / 'blocks.csv')}")
    print(f"Wrote {gm.write_vtk(out / 'blocks.vtk')}")
    for e in el:
        gm.grade_tonnage(element=e).to_csv(out / f"grade_tonnage_{_safe(e)}.csv", index=False)
        print(f"Wrote {out / f'grade_tonnage_{_safe(e)}.csv'}")
        for name in gp.FIGURES:
            _keep(gp.draw(name, gm, e, project.name), out / f"{_safe(name.lower())}_{_safe(e)}.png", 700)
    if a.pit:
        from .pit import optimise

        shell = optimise(gm, el[0], ground_surface(project, gm.x, gm.y, dem), *a.pit, a.recovery, a.slope)
        _keep(gp.pit_figure(shell, project.name), out / "pit.png", 700)
        for k, v in shell.summary.items():
            print(f"  {k}: {v:,.6g}" if isinstance(v, float) else f"  {k}: {v}")
    print("An estimate from the drilling, not a reported mineral resource.")
    return 0


def _well(a):
    from .io import load_project
    from .wellplot import well_figure

    project = load_project(a.data)
    ids = [a.borehole] if a.borehole else [b.id for b in project if len(b.construction)]
    if not ids:
        print("No well construction in this project (Construction sheet)", file=sys.stderr)
        return 2
    for bid in ids:
        try:
            _keep(well_figure(project.borehole(bid), project.legend, project.name), Path(a.out) / f"{_safe(bid)}_well.{a.format}")
        except (KeyError, ValueError) as e:
            print(e.args[0], file=sys.stderr)
            return 2
    return 0


def _survey(a):
    from .io import load_project
    from .survey import survey_figure, trajectory_table

    project = load_project(a.data)
    try:
        _keep(survey_figure(project, project.name), Path(a.out) / "survey.png", 700)
    except ValueError as e:
        print(e, file=sys.stderr)
        return 2
    trajectory_table(project).round(3).to_csv(Path(a.out) / "drillhole_paths.csv", index=False)
    print(f"Wrote {Path(a.out) / 'drillhole_paths.csv'}")
    return 0


def _studio(a):
    import importlib.util

    missing = [m for m in ("PySide6", "pyvista", "pyvistaqt") if importlib.util.find_spec(m) is None]
    if missing:
        print(f"The desktop studio needs: {', '.join(missing)}.\n"
              "Install them with:  pip install \"litholog[gui]\"", file=sys.stderr)
        return 2
    from .studio.app import main as studio_main

    return studio_main([])


def _openhydro(a):
    from .io import load_project
    from .openhydro import export_openhydro, parse_layer_option

    project = load_project(a.data, legend=a.legend)
    try:
        paths = export_openhydro(project, a.out, parse_layer_option(a.layers), a.level)
    except ValueError as e:
        print(e, file=sys.stderr)
        return 2
    for kind, path in paths.items():
        print(f"Wrote {path}  ({kind})")
    print("Import them in OpenHydro Studio: Data > Subsurface > Soundings and Data > Wells > Observation.")
    return 0


def _safe(name: str) -> str:
    return "".join(ch if ch.isalnum() or ch in "-_." else "_" for ch in name)


if __name__ == "__main__":
    raise SystemExit(main())
