# LithoLog Studio 7.0: tutorial

The tutorial project is a **synthetic** site of 16 boreholes on a 2.4 km grid, drilled 80 to 110 m deep through seven
units: soil, clay, sand, shale, limestone, sandstone and granite. It is made to show the tools. None of its numbers
describe a real place.

Files beside this guide:

| File | Used in |
|---|---|
| `boundary.kml`, `boundary.geojson` | Home > Boundary |
| `dem_surface.asc` | Home > Terrain |
| `geophysics_BH01.las` | Boreholes > LAS curves |
| `stratigraphic_constraints.csv` | 3D Model > Constraints |
| `water_chemistry.csv` | Analysis > Hydrochemistry |

## 1. Load the data

1. Press **Tutorial project** on the Start page. The boundary and the elevation model come with it and the 3D model builds
   by itself.
2. For your own site **Home > Boundary** cuts the model to the study area. **Home > Terrain** opens an elevation model or
   fetches the Copernicus 30 m surface once you give the coordinate system.
3. Press **Boreholes > Validate**. Errors and warnings are listed with the borehole and depth.

## 2. Logs, wells and surveys

1. Open the **Boreholes** page and click a borehole in the list. The log shows lithology patterns, descriptions, SPT, core
   recovery, RQD, well construction, water level and any downhole curves.
2. Change the scale, the depth unit or the tracks under **Log settings**. The log is drawn again at once.
3. **Export PDF > All strip logs in one PDF** writes one page or more per borehole into one file.
4. **LAS curves** adds the curves of `geophysics_BH01.las` to BH-01.
5. **Well casing** draws the well from the Construction sheet. **3D survey** computes the paths from the Survey sheet.
6. **USCS soil**, **SPT N60** and **RQD** are calculators. SPT N60 needs the rod length, hammer energy and the effective
   stress or the water table.

## 3. Sections and fence

1. Open the **Sections** page. A first section is drawn between the two boreholes farthest apart.
2. Press **Draw line** and drag a line across the plan view. Boreholes near it are brought onto the section.
3. **New section**: choose BH-01, BH-06, BH-11 and BH-16 in that order.
4. Set **Layers from** to **3D model** to see the model cut along the line.
5. **Measure** a dip and **Annotate** a contact. **Fence diagram** joins every borehole.

## 4. Maps

1. Open the **Maps** page. The ground is drawn from the elevation model.
2. **New map**: map the water table or the top, base or thickness of a unit. Each map stays in the list.
3. Try another method, contour interval or colours under **Map settings**.
4. **Export map** saves the page, the grid (.asc) or a Surpac surface (.dtm).

## 5. The 3D model

1. Drag to orbit and click a side of the cube to look from there. Click the eyes in the list to hide units.
2. Turn on **Clip plane**, choose an axis and move the slider. **Cut-out corner** takes a quarter of the model out.
3. **Horizons** correlates layers and suits bedded ground. **Voxel** interpolates each unit as an indicator and suits
   lenses. Press **Build 3D model** after a change.
4. **Influence** sets how far a borehole reaches. **Constraints** loads pinch-outs and control points.
5. **Export model** saves a picture of a set size, a 3D web page, solids, ParaView, AutoCAD DXF, Google Earth and volumes.

## 6. Grades and earthworks

1. **3D Model > More > Mining > Block model**: choose `fe`, ordinary kriging, 50 m by 50 m by 4 m blocks and 2 m composites.
   The Mining page shows the grade-tonnage curve, swath plots, variogram, composites and cross-validation.
2. Look at the swath plots and cross-validation first. A model that does not follow its composites should not be reported.
3. **Ultimate pit** asks for a price, costs, recovery and slope. The pit is drawn in the 3D view.
4. **Cut and fill** compares two surfaces, for example the ground with a level at 140 m.

## 7. Groundwater and chemistry

1. **Analysis > Aquifer and storage** uses one of the two water-level campaigns (15 May 2025 and 20 November 2025).
2. **Recharge** compares the two campaigns. Enter the rainfall and specific yield of your own site: nothing is filled
   in for you.
3. **Hydrochemistry**: load `water_chemistry.csv`. Choose a figure in the list on the right. Colour the points by aquifer
   or year. **Water quality map** interpolates any ion or index.
4. **Fractures** draws the stereonet and the rose of strikes. **Cross-validation** leaves out each borehole in turn to
   show how well the layers are predicted.

## 8. Save and share

1. **Home > Save project** keeps the data links, settings, sections, maps, views, boundary, elevation model, constraints
   and layer colours in one `.litholog` file. Projects saved by earlier versions still open.
2. **Export > Picture of a set size** asks for the width and DPI. Use 600 DPI or more for print.
3. **Home > Export > Project dossier** zips the logs, tables, CAD and Google Earth files.
