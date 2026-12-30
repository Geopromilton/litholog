# Working on LithoLog Studio

For coding agents and for people. Read it before the first change. How to run the checks: [CONTRIBUTING.md](CONTRIBUTING.md).

## Purpose

LithoLog Studio turns one workbook of borehole data into strip logs, cross-sections, fence diagrams, contour maps and 3D
lithology models with volumes. Geologists, hydrogeologists and geotechnical engineers put its numbers into reports, so a
wrong volume that looks right is the worst fault it can have.

It is one Python library with three ways in: the command line, a Streamlit app and a desktop studio for Windows.

## Data flow

```
workbook, CSV folder, AGS4, GMS text       io.py, ags.py              load_project() -> project.Project
   -> checks                               validate.py                validate() -> list of Issue (error, warning, info)
   -> units of each hole, correlation      correlate.py, horizons.py
   -> interpolation                        grid.py (2D), geostat.py (3D), property3d.py
   -> models                               model3d.py (voxels), horizons.py (layers), strat.py, grade_model.py
   -> volumes                              BlockModel.volumes(), horizon_volumes(), aquifer.py, recharge.py,
                                           earthworks.py, pit.py
   -> figures                              striplog.py, section.py, fence.py, maps.py, wellplot.py, hydrochem.py,
                                           chemplots.py, gradeplots.py, fractures.py
   -> files                                PDF, PNG, SVG, dxf.py, kmz.py, surpac.py, openhydro.py, VTK, ESRI ASCII, CSV
```

`validate()` reports and never repairs. Loading does not call it: the command `litholog validate`, the browser app and
the studio do. The library itself draws and estimates whatever it is given.

## Package map

| Where | What |
|---|---|
| `litholog/project.py`, `io.py`, `patterns.py` | the data in memory, reading it, the lithology legend |
| `litholog/boundary.py`, `dem.py`, `constraints.py`, `las.py`, `imagery.py` | other input: study area, ground, geologist's constraints, logs, pictures |
| `litholog/survey.py`, `geotech.py`, `quality.py`, `speciation.py` | hole paths, SPT and soil classes, water indices, mineral saturation |
| `litholog/validation.py` | leave-one-out check of the models (not the check of the input, that is `validate.py`) |
| `litholog/cli.py`, `app.py` | command line, Streamlit app |
| `litholog/studio/` | desktop studio (PySide6, PyVista). It holds no calculations of its own |
| `litholog/data/` | what the installed program opens as its example: the same files as in `examples/` |
| `examples/` | example workbook and tutorial data, all synthetic |
| `tests/` | see "Tests" below |
| `streamlit_app.py`, `litholog_studio_entry.py` | start the browser app and the packed studio |

## Commands

| To | Run |
|---|---|
| install for work on the code | `pip install -e ".[gui,dev]"` (Python 3.10 or newer) |
| start the Streamlit app | `streamlit run streamlit_app.py` or `litholog app` |
| start the desktop studio | `litholog studio` or `python litholog_studio_entry.py` |
| check that the studio works | `python litholog_studio_entry.py --self-check report.txt` |
| run all tests | `pytest -q` (Linux without a screen: `xvfb-run -a -s "-screen 0 1600x1000x24" pytest -q`) |
| run the tests of the calculations only | `pytest -q tests/test_known_answers.py tests/test_examples.py tests/test_numerics.py tests/test_mining.py` |
| measure coverage | `pytest -q --cov --cov-report=term-missing` |
| check style and layout | `ruff check .` and `ruff format --check .` |
| compare the example results | `python tests/examples_summary.py` |
| build the Windows program | `python -m PyInstaller --noconfirm --clean --workpath build_exe --distpath dist LithoLogStudio.spec`, on Windows with `pip install -e ".[gui]" pyinstaller` |

The Windows installer is made and tested by the workflow `build-windows.yml`, on each push to `main`, on tags `v*` and by
hand in the Actions tab.

## Rules

1. **Input files stay readable.** Sheets, columns, headings, units and the depth reference may be added to, never renamed,
   removed or given another meaning. `tests/data/input_schema.json` lists what must keep working.
   - Depths are metres below the collar and grow downwards. `From` is the top of an interval, `To` its base.
   - X, Y and elevation are metres in one projected coordinate system.
   - Dips of the Survey sheet are negative downwards: -90 is vertical. Dips of the Fractures sheet are 0 to 90.
   - Ions are in mg/L. SPT N is in blows, RQD and recovery in per cent, diameters in mm.
   - Project files (`.litholog`) of older versions must open.
2. **Interpolation and volume code has unit tests.** New code there comes with a test in the same pull request.
3. **No paths of one computer.** Use the package folder, `litholog/paths.py` or an argument. A test looks for them.
4. **Figures can be made again from `examples/`.** A figure in the README or the manual comes from the example data by a
   command or a menu, not from private data. The same input gives the same picture.
5. **No data of clients or real sites in the repository.** It is public. The examples are synthetic.
6. **Printed figures** are in Times New Roman (`style.py`), at least 600 DPI for publication, without text over text.
7. **Bad data is reported, not repaired in silence.** A new assumption goes into `project.notes` or an `Issue`.
8. **Ask first** before you add or upgrade a dependency, delete files or rewrite history.

## Geoscience safety

Never change the results of lithology interpolation, contours or volumes in silence. This covers `grid.py`, `geostat.py`,
`horizons.py`, `model3d.py`, `correlate.py`, `strat.py`, `solid.py`, `property3d.py`, `grade_model.py`, `aquifer.py`,
`recharge.py`, `earthworks.py`, `pit.py` and the contours in `maps.py` and `dxf.py`. A new default, a rounding, a tolerance,
the order of boreholes or a newer SciPy can change results as much as a new formula.

For any change there:

1. Write a test first whose answer is known without the program: worked out by hand, from a published example or from the
   geometry. A number copied from the program's own output is no such answer.
2. Run `python tests/examples_summary.py`. It lists every number of the example data that has moved.
3. If numbers moved on purpose, get the geologist's agreement. Then run it with `--write` and put the old and new numbers
   and the reason in the pull request and in `litholog/data/RELEASE_NOTES.md`.
4. Never loosen a tolerance or edit an expected number to turn a test green.

A test marked `xfail` records a known fault. Leave the mark until the fault is fixed.

## Do not touch unless asked

- `packaging/`
- the launchers: `LithoLogStudio.bat`, `Launch_LithoLog_Studio.bat`, `Create-Desktop-Shortcut.ps1`, `build_exe.ps1`,
  `repack.ps1`, `Launcher.cs`
- `LithoLogStudio.spec` and `.github/workflows/build-windows.yml`, which make the program people install
- `docs/archive-5.2/`

## Tests

| File | Guards |
|---|---|
| `test_known_answers.py` | interpolation, contours and volumes against answers worked out by hand |
| `test_examples.py` | the example data: numbers, figures, input format, bad data |
| `test_numerics.py`, `test_mining.py`, `test_chemistry.py` | survey, SPT, kriging, pit and chemistry against published or independent results |
| `test_studio.py`, `test_graphics.py` | the desktop studio in a real window |
| `data/expected_examples.json`, `data/input_schema.json` | what the two example tests compare with |

## Definition of done

- `ruff check .`, `ruff format --check .` and `pytest -q` pass.
- The example data gives the same numbers. If a change was agreed, it is written down as above.
- `examples/` and `litholog/data/` still hold the same files.
- README, `docs/USER_MANUAL.md` and the release notes say what the user will notice. Say what you could not check.
