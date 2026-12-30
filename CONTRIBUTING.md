# Contributing

Faults, ideas and pull requests are welcome. [AGENTS.md](AGENTS.md) explains how the code is laid out and which rules
protect the results. They hold for people too.

## Set up

Python 3.10 or newer.

```bash
git clone https://github.com/Geopromilton/litholog.git
cd litholog
python -m venv .venv
.venv\Scripts\activate          # Linux and macOS: source .venv/bin/activate
pip install -e ".[gui,dev]"
pre-commit install              # once: checks the files of each commit
```

## The checks that GitHub runs

The workflow `tests` runs these on every push and pull request. Run them before you push.

```bash
ruff check .                                      # mistakes in the code
ruff format --check .                             # layout of the code
pytest -q --cov --cov-report=term-missing         # all tests, with the lines that no test reaches
```

- `ruff check --fix .` and `ruff format .` repair most of what the first two find.
- On Linux without a screen put `xvfb-run -a -s "-screen 0 1600x1000x24"` before `pytest`. The desktop tests also need the
  graphics libraries that are listed in `.github/workflows/test.yml`. On Windows they open windows for a moment.
- GitHub repeats the tests on Python 3.10 to 3.14. One version is enough at home.
- `pre-commit run --all-files` runs ruff and looks for spaces at line ends and missing last line ends.

The files in the list at the end of `ruff.toml` were written before the layout check and are left out of it. Please don't
reformat them together with another change.

## If you change a calculation

Interpolation, contours and volumes need a test with an answer known beforehand. Then compare the example data:

```bash
python tests/examples_summary.py
```

It prints every number that has moved. [AGENTS.md](AGENTS.md#geoscience-safety) says what to do then.

## Pull requests

- One subject for each pull request. Say what a user would notice.
- Name what you could not test, such as Windows or a real survey file.
- Never attach borehole data of a client or a real site. Rebuild the fault with a few made-up rows instead.
