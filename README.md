# LithoLog Studio

Borehole logs, cross-sections, 3D geology, groundwater, water chemistry, geotechnics and grade models from one
Excel workbook. Free and open source (MIT). Version 7.0.0.

![LithoLog Studio](docs/images/studio_model.png)

| Interface | Start it with | Install |
|---|---|---|
| **Desktop studio** | `litholog studio` or `LithoLogStudio.bat` | `pip install -e ".[gui]"` |
| **Command line** | `litholog ...` or `python -m litholog ...` | `pip install -e .` |
| **Browser app** | `litholog app` | `pip install -e ".[app]"` |

**Windows without Python:** `LithoLog-Studio-7.0.0-Setup.exe` installs the desktop studio for your own account, with a
Start menu entry and a desktop shortcut. It needs no administrator. The "Build Windows Studio" workflow in the Actions tab
makes it as the download `LithoLog-Studio-Setup`. The installer isn't signed, so Windows may ask before it runs.

**With Python:** version 3.10 or newer.

## Quick start

```bash
litholog template my_site.xlsx              # workbook with example rows, ready to fill in
litholog validate my_site.xlsx              # overlaps, gaps, bad depths, unknown codes
litholog striplog my_site.xlsx              # strip logs in ./striplogs
litholog section my_site.xlsx -b BH-01 BH-02 BH-03
litholog chemistry my_site.xlsx --by aquifer
litholog grades my_site.xlsx -e fe --cell 50 --dz 4
```

In the studio press **Home > Tutorial project**. [examples/tutorial/TUTORIAL_GUIDE.md](examples/tutorial/TUTORIAL_GUIDE.md)
goes through every tab with that data. [docs/USER_MANUAL.md](docs/USER_MANUAL.md) explains the methods and their limits.
The tutorial project is synthetic.

## What it reads

An Excel workbook, a folder of CSV files with the same names, an **AGS4** ground-investigation file (`.ags`), a GMS
borehole text file or LAS 2.0 curves. Boundaries come from Shapefile, KML or GeoJSON. Ground surfaces come from GeoTIFF,
ESRI ASCII, HGT or a Copernicus 30 m download inside the studio.

| Sheet | One row per | Key columns |
|---|---|---|
| Boreholes | borehole | Borehole ID, X, Y, Elevation, Total depth |
| Lithology | interval | Borehole ID, From, To, Code, Description |
| Construction | well element | Borehole ID, From, To, Element, Diameter, Material |
| WaterLevels | reading | Borehole ID, Date, Depth to water |
| Downhole | reading | Borehole ID, Depth, Parameter, Value, Unit |
| Geotech | test or core run | Borehole ID, From, To, SPT N, N60, RQD, Recovery |
| WaterQuality | sample | Borehole ID, Date, Ca, Mg, Na, K, HCO3, CO3, SO4, Cl, NO3, F, pH, EC, TDS |
| Survey | station | Borehole ID, Depth, Dip, Azimuth |
| Assays | interval | Borehole ID, From, To, grades, Density |
| Fractures | fracture | Borehole ID, Depth, Dip, Dip direction, Aperture, Yield |
| Legend | lithology code | Code, Name, Color, Pattern |

Only Boreholes and Lithology are needed. The others switch on the tools that use them.

## Commands

| Command | Does |
|---|---|
| `template`, `validate`, `convert` | create, check or convert a workbook (AGS4, GMS text and CSV folders go in) |
| `striplog`, `section`, `fence` | strip logs, cross-sections with well construction, fence diagrams |
| `well`, `survey` | well-construction drawings, drillhole paths by minimum curvature |
| `map` | contour maps and ESRI ASCII grids (IDW, linear or kriging) |
| `model` | 3D lithology solids, volumes and saturated storage |
| `chemistry` | 14 water-chemistry figures and a results workbook |
| `piper`, `stiff` | one diagram on its own |
| `grades` | grade block model, grade-tonnage, swath plots, variogram, cross-validation and an ultimate pit |
| `dxf`, `kmz` | AutoCAD DXF and Google Earth |
| `openhydro` | layer bases and observation wells for OpenHydro Studio |
| `legend` | print or draw the lithology legend |
| `studio`, `app` | open the desktop studio or the browser app |

`litholog COMMAND --help` lists the options of each one.

## Use with OpenHydro Studio

```bash
litholog openhydro my_site.xlsx -o openhydro_import --layers "Soil=SOIL;Weathered=CLAY,SAND;Rock=LST,GRN"
```

This writes `litholog_soundings.csv` (depth of each layer base below ground, a zero-thickness layer where a hole lacks
that unit, blanks where the hole stops short) and `litholog_observation_wells.csv` (collar, well depth and depth to
water). Import them in OpenHydro Studio with *Data > Subsurface > Soundings* and *Data > Wells > Observation*. The X and Y
in the workbook must already be in the model's projected CRS. Leave out `--layers` to use one layer per lithology code,
ordered by average depth.

## Python

```python
from litholog import load_project, export_boreholes_dxf, export_kmz, save_piper

project = load_project("my_site.xlsx")
export_boreholes_dxf(project, "site.dxf")
export_kmz(project, "site.kmz", crs="EPSG:32643")
if len(project.water_quality):
    save_piper(project, "piper.png")
```

## How far to trust it

| Area | Checked against |
|---|---|
| Minimum curvature, SPT N60 and (N1)60, charge balance, cut and fill | exact results and published factor tables (`tests/test_numerics.py`) |
| Mineral saturation (calcite, dolomite, gypsum) | the seawater example of the PHREEQC manual, within 0.03 |
| Kriging weights, variance and block kriging | a separate hand-built solution (`tests/test_mining.py`) |
| Layer volumes, wedges, pinch-outs, saturated storage, contours | answers worked out by hand on a square site (`tests/test_known_answers.py`) |
| Ultimate pit | every possible pit on 260 small random models |
| AGS4 import | a small hand-written file only. Compare the first real file you load with its PDF logs |

**Grade models are a screening tool.** They haven't been compared with commercial packages on a real deposit. The search
pass that filled a block shows how well it is informed, but it is not a JORC, NI 43-101 or UNFC class: that is a Competent
Person's decision. The ultimate pit has no ramps, scheduling, discounting or minimum mining width.

## Development

```bash
pip install -e ".[gui,dev]"
pytest -q                     # on Linux without a screen: xvfb-run -a pytest -q
```

[CONTRIBUTING.md](CONTRIBUTING.md) lists the checks that GitHub runs. [AGENTS.md](AGENTS.md) holds the data flow, the rules
for the calculations and what coding agents must leave alone.

```
litholog/            library, command line, browser app (app.py)
litholog/studio/     desktop studio (PySide6 + PyVista)
tests/               pytest suite
examples/            sample workbook and tutorial data
docs/                user manual
```

Logs go to `%LOCALAPPDATA%\LithoLog Studio` (or `~/.litholog`). Set `LITHOLOG_HOME` to put them somewhere else.

## Licence

MIT. RockWorks, GMS, Surpac, AutoCAD and Google Earth are trademarks of their owners. LithoLog Studio is independent
software that reads and writes some of their file formats.
