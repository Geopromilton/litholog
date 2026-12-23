---
title: "LithoLog Studio 6.0"
subtitle: "User manual"
---

# What it is

LithoLog Studio turns one Excel workbook of boreholes into strip logs, cross-sections, a 3D geological model, groundwater
volumes, water-chemistry figures and grade models. It is free and open source under the MIT licence. This manual describes
what each tool does, the method behind it and where the method stops being reliable. Every picture here is a screenshot of
version 6.0 with the tutorial project, which is synthetic.

![The studio with the tutorial model](images/studio_model.png)

The program opens on a start page with four choices: the tutorial project, your own borehole data, a saved project or a new
workbook to fill in. The projects you used last are listed below them.

![The start page](images/start_page.png)

The ribbon at the top holds the tools in seven tabs: Home, Boreholes, Sections, Maps, 3D Model, Analysis and View. The
Project panel on the left lists boreholes and units: untick one to hide it. The Properties panel on the right sets the model.
Each result opens as a page in the middle. Messages at the bottom record what was done and what to check.

# Installing on Windows

1. Run **LithoLog-Studio-6.0.1-Setup.exe**. It installs for your own account and needs no administrator.
2. Leave **Put a shortcut on the desktop** ticked then press **Install**.
3. Start LithoLog Studio from the desktop or the Start menu.

The installer isn't signed, so Windows may show a blue warning. Choose **More info** then **Run anyway** if the file came from
the LithoLog page on GitHub. To update, run the newer installer over the old one. To remove the program use **Settings > Apps**.
Your data and project files stay where they are in both cases.

# Data

Start with `litholog template my_site.xlsx` or save the tutorial data with **Home > Save data** and replace the rows. Only
the Boreholes and Lithology sheets are needed.

| Sheet | Columns |
|:---|:-------|
| Boreholes | Borehole ID, X, Y, Elevation (m amsl), Total depth (m) |
| Lithology | Borehole ID, From (m), To (m), Code, Description |
| Construction | Borehole ID, From, To, Element, Diameter (mm), Material |
| WaterLevels | Borehole ID, Date, Depth to water (m bgl) |
| Downhole | Borehole ID, Depth, Parameter, Value, Unit |
| Geotech | Borehole ID, From, To, SPT N, N60, RQD (%), Recovery (%) |
| WaterQuality | Borehole ID, Date, ions in mg/L, pH, EC (uS/cm), TDS (mg/L) |
| Survey | Borehole ID, Depth, Dip (deg), Azimuth (deg) |
| Assays | Borehole ID, From, To, one column per grade, Density (t/m3) |
| Fractures | Borehole ID, Depth, Dip, Dip direction, Aperture (mm), Yield (lps) |
| Legend | Code, Name, Color, Pattern |

- **X and Y** must be in metres (UTM, for example), not degrees.
- **Dip** is measured from the horizontal and is negative downwards. A column named Inclination is read as the angle from
  the vertical.
- **Alkalinity as CaCO3** is accepted in place of HCO3 and converted.
- **Assays below detection** such as `<0.01` are taken as half the limit. The messages say how many there were.
- **Lithology patterns** can be given as a pattern name or a rock name. A code that is not in the legend takes the look
  of the rock its name mentions.

**Other files.** An AGS4 file (`.ags`) opens directly. Collars (LOCA), strata (GEOL), SPT (ISPT), core runs (CORE) and water
strikes (WSTG) are read and any other group is named in the messages. LAS 2.0 curves go in through **Boreholes > CWLS LAS**.
GMS borehole text files and folders of CSV files also open.

**Boundary and ground.** The boundary can be a Shapefile, KML or GeoJSON polygon. The ground can be a GeoTIFF, ESRI ASCII or
HGT file. **Download DEM** fetches the Copernicus GLO-30 surface for the site. It is a surface model, so trees and buildings
are part of it and its height can differ from a levelled collar by several metres. Without a DEM the ground is drawn through
the collars.

**Validate data** checks for overlaps, gaps, intervals below the total depth, unknown codes, missing or repeated positions
and impossible values. Do this first.

# Logs, wells and geotechnics

![Strip log](images/strip_log.png)

**Strip log** draws depth, elevation, lithology, description, SPT, RQD, downhole curves, well construction and the water
level. The SPT column says whether it shows field N or N60. **All logs (PDF)** writes every borehole to one file.

![Well construction](images/well_construction.png)

**Well Casing** draws the well from the Construction sheet. **3D Survey** computes each path by minimum curvature:

$$\Delta N = \frac{\Delta MD}{2}\left(\sin I_1\cos A_1 + \sin I_2\cos A_2\right)RF, \qquad RF = \frac{2}{\beta}\tan\frac{\beta}{2}$$

where $I$ is the inclination from the vertical, $A$ the azimuth and $\beta$ the dogleg angle between two stations.

**SPT N60** applies

$$N_{60} = N\,\frac{ER}{60}\,C_B\,C_S\,C_R, \qquad (N_1)_{60} = N_{60}\sqrt{\frac{P_a}{\sigma'_v}}$$

with the overburden factor capped at 2. Enter the depth to water so that the effective stress is right. **USCS Soil** follows
ASTM D2487 from the grading and the Atterberg limits. **Deere RQD** gives the rock-quality class.

# Sections, fences and maps

![Cross-section](images/section.png)

**New section** joins boreholes in the order you choose. Units are matched by comparing whole sequences, so a layer that is
missing from one hole pinches out. The correlation is the software's reading of the logs. Check it against the geology.

![Contour map](images/map.png)

**New map** draws the ground, the water table or the top, base, depth or thickness of a unit. **Grid (.asc)** and
**Surpac (.dtm)** save the surface on show. **Surpac (.str)** saves the borehole paths as strings.

# The 3D model

![Cut plane through the model](images/cut_plane.png)

| Method | How | Suits |
|:---|:------|:---|
| Horizons | matches layers between boreholes, interpolates each thickness and stacks them down from the ground | bedded or layered ground |
| Voxel | interpolates each unit as a 0 to 1 indicator and gives each cell the likeliest unit | lenses, irregular bodies |

Surfaces are interpolated by inverse distance, kriging, linear or smooth triangulation. **Borehole influence** sets the
search radius, the number of neighbours and the variogram. **Constraints** loads points and lines where a unit is absent or
pinches out or where a surface is known. The messages say what share of the study area lies between boreholes. Beyond them the
model is extrapolated.

There is no fault modelling. Split a faulted site into blocks with a boundary for each one and model them separately.

**Exports:** an interactive web page, solids (OBJ, STL, VTP), ParaView, volumes, AutoCAD DXF and Google Earth. Google Earth
needs the coordinate system of the boreholes (EPSG code).

# Grades and earthworks

![Block model](images/block_model.png)

**Block Model** needs the Assays sheet. The steps are:

1. **Composites:** assays are cut to equal lengths weighted by length and by density if given. Hard contacts are optional.
2. **Position:** each composite is placed along the surveyed path of its hole.
3. **Estimation:** ordinary block kriging, inverse distance or nearest neighbour in two search passes, the second twice as wide. The
   variogram is fitted automatically and shown. Look at it before you trust the kriging.
4. **Limits:** blocks above the ground, outside the boundary or outside the chosen unit are left out.

![Grade-tonnage curve](images/grade_tonnage.png)

The Mining page shows the grade-tonnage curve, swath plots, variogram, composites and leave-one-hole-out cross-validation.
Kriged grades are smoother than the real ones, so tonnage above a high cut-off is usually misjudged.

**A search pass is not a resource category.** Classifying a resource under JORC, NI 43-101 or UNFC is the decision of a
Competent Person.

![Ultimate pit](images/ultimate_pit.png)

**Ultimate pit** finds the pit with the greatest undiscounted value for the price, costs, recovery and slope you enter. It is
solved exactly as a minimum cut. It has no ramps, benches, schedule or minimum mining width, so it is a screening shell
and not a design.

![Cut and fill](images/cut_and_fill.png)

**Cut & Fill** compares any two surfaces: the ground, a level, a DEM file or the top or base of a unit.

# Groundwater

**Aquifer & storage** interpolates the water table of one campaign and gives the saturated volume of each unit. Drainable
storage is that volume times the specific yield you enter.

**Recharge (WTF)** compares a pre-monsoon and a post-monsoon campaign as in the GEC-2015 method:

$$R = \sum_i V_i\,S_{y,i} + D$$

where $V_i$ is the volume of unit $i$ between the two water tables, $S_{y,i}$ its specific yield and $D$ the draft during the
season. The rainfall-infiltration result is given beside it. Rainfall, draft and specific yield are always yours to enter.

# Water chemistry

![Water chemistry](images/chemistry.png)

Load samples with **Analysis > Hydrochemistry** or use the WaterQuality sheet.

| Figure | Shows | Source |
|:---|:-----|:----|
| Piper, Durov, Chadha | water type and evolution | Piper 1944, Durov 1948, Chadha 1999 |
| Stiff, Schoeller | ion pattern of each sample | Stiff 1951, Schoeller |
| Gibbs | rainfall, rock or evaporation control | Gibbs 1970 |
| Ion ratios and exchange | sources of ions, cation exchange | ratios in meq/L |
| Mineral saturation | calcite, dolomite, gypsum and fluorite | constants used by PHREEQC |
| EWQI, box plots | drinking quality | BIS 10500:2012 and WHO limits |
| Health risk | hazard quotient of fluoride and nitrate | USEPA 1989 |
| USSL, Wilcox, IWQI | irrigation quality | USSL 1954, Wilcox 1955, Meireles et al. 2010 |

- **Ion balance:** samples outside 5 percent are named in the messages. Check them before you interpret anything.
- **IWQI:** this index puts very dilute water in its worst class because low salinity harms soil structure. Read it with
  the USSL diagram.
- **Health risk:** body weight, intake and reference doses are fixed defaults. Say so if you publish the result.
- **Water quality map:** a map of an index hides how few wells are behind it. Give the number of samples in the caption.

# Fractures and cross-validation

![Fractures](images/fractures.png)

**Fractures** draws a lower-hemisphere equal-area stereonet, the rose of strikes and the fracture count by depth.
**Cross-validation** leaves out each borehole in turn and predicts it from the rest, for four interpolation methods. Use the
method with the lowest error for your site.

# Saving and printing

- **Save project** writes a `.litholog` file with links to your data, settings, boundary, DEM, constraints, LAS files and
  layer colours. Keep it beside the data. Projects from version 5.2 (`.llproj`) also open.
- **Save image** asks for the width, height and resolution. Use at least 600 DPI for print.
- **Save page** writes the 2D figure as PDF or SVG.
- **Project Dossier** zips logs, tables, CAD and Google Earth files together.

# Command line and browser app

Every main tool also runs without the studio. `litholog --help` lists the commands and `litholog app` opens the browser app.

```bash
litholog striplog my_site.xlsx
litholog chemistry my_site.xlsx --by aquifer --dpi 700 -f tif
litholog grades my_site.xlsx -e fe --cell 50 --dz 4 --pit 100 2.5 8
```

# If something goes wrong

| Message or problem | What to do |
|:----|:------|
| No Boreholes or Lithology sheet found | name the sheets as in the Data section or start from the template |
| The model stops at some boreholes | open Borehole influence and raise the search radius |
| Google Earth puts the site in the wrong place | the coordinate system is wrong: use the EPSG code of your UTM zone |
| A picture is too small in print | use Save image and set the width in mm and at least 600 DPI |
| Anything else | the log in `%LOCALAPPDATA%\LithoLog Studio` holds the full error |
