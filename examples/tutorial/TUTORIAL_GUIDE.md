# LithoLog Studio 6.0: tutorial

The tutorial project is a **synthetic** site of 16 boreholes on a 2.4 km grid, drilled 80 to 110 m deep through seven
units: soil, clay, sand, shale, limestone, sandstone and granite. It is made to show the tools. None of its numbers
describe a real place.

Files beside this guide:

| File | Used in |
|---|---|
| `boundary.kml`, `boundary.geojson` | Home > Boundary |
| `dem_surface.asc` | Home > DEM |
| `geophysics_BH01.las` | Boreholes > CWLS LAS |
| `stratigraphic_constraints.csv` | 3D Model > Constraints |
| `water_chemistry.csv` | Analysis > Hydrochemistry |

## 1. Load the data

1. Press **Home > Tutorial project**. The 16 boreholes appear in the Project panel and the 3D model builds by itself.
2. Press **Home > Boundary** and pick `boundary.kml`. The model is cut to the study area.
3. Press **Home > DEM** and pick `dem_surface.asc`. Switch it on and off with **View > Terrain**.
   For your own site **Home > Download DEM** fetches the Copernicus 30 m surface once you give the coordinate system.
4. Press **Boreholes > Validate data**. Errors and warnings are listed with the borehole and depth.

## 2. Logs, wells and surveys

1. Click a borehole in the Project panel then **Boreholes > Strip log**. The log shows lithology patterns, descriptions,
   well construction, water level and any downhole curves.
2. **All logs (PDF)** writes one page or more per borehole into one PDF.
3. **CWLS LAS** adds the curves of `geophysics_BH01.las` to BH-01. Draw the strip log again to see them.
4. **Well Casing** draws the well from the Construction sheet. **3D Survey** computes the paths from the Survey sheet.
5. **USCS Soil**, **SPT N60** and **Deere RQD** are calculators. SPT N60 needs the rod length, hammer energy and the
   effective stress or the water table.

## 3. Sections, fence and maps

1. **Sections > New section**: choose BH-01, BH-06, BH-11 and BH-16 in that order. Set the vertical exaggeration.
2. **Sections > Fence diagram** joins every borehole.
3. **Maps > New map**: map the ground, the water table or the top, base or thickness of a unit.
   **Grid (.asc)** and **Surpac (.dtm)** save the surface of that map.

## 4. The 3D model

1. Pick the method in the Model panel. **Horizons** correlates layers and suits bedded ground. **Voxel** interpolates
   each unit as an indicator and suits lenses.
2. **Borehole influence** sets how far a borehole reaches. **Constraints** loads pinch-outs and control points.
3. **Cut plane** slices the model. **Layer properties** changes colours, patterns and visibility.
4. Export with **3D web page**, **Solids**, **ParaView**, **AutoCAD DXF**, **Google Earth** and **Volumes**.

## 5. Grades and earthworks

1. **3D Model > Block Model**: choose `fe`, ordinary kriging, 50 m by 50 m by 4 m blocks and 2 m composites.
   The Mining page shows the grade-tonnage curve, swath plots, variogram, composites and cross-validation.
2. Look at the swath plots and cross-validation first. A model that does not follow its composites should not be reported.
3. **Ultimate pit** asks for a price, costs, recovery and slope. The pit is drawn in the 3D view.
4. **Cut & Fill** compares two surfaces, for example the ground with a level at 140 m.

## 6. Groundwater and chemistry

1. **Analysis > Aquifer & storage** uses one of the two water-level campaigns (15 May 2025 and 20 November 2025).
2. **Recharge (WTF)** compares the two campaigns. Enter the rainfall and specific yield of your own site: nothing is filled
   in for you.
3. **Hydrochemistry**: load `water_chemistry.csv`. Change the figure in the list at the top. Colour the points by aquifer
   or year. **Water quality map** interpolates any ion or index.
4. **Fractures** draws the stereonet and the rose of strikes. **Cross-validation** leaves out each borehole in turn to
   show how well the layers are predicted.

## 7. Save and share

1. **Home > Save project** keeps the data links, settings, boundary, DEM, constraints and layer colours in one
   `.litholog` file. Projects saved by version 5.2 still open.
2. **Save image** asks for the width, height and DPI. Use 600 DPI or more for print.
3. **Project Dossier** zips the logs, tables, CAD and Google Earth files.
