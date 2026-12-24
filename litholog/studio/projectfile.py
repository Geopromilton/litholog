"""LithoLog project files (.litholog, older .llproj): JSON with the paths of the data and all settings.

Paths are stored relative to the project file when possible, so a project folder can be copied to
another computer. Version 1 files (earlier releases) open as before; they held no settings.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

FORMAT = "litholog-project"
VERSION = 2
PATHS = ("data", "legend", "boundary", "dem", "constraints", "wells", "chemistry", "picture")


def _rel(p, base):
    if not p:
        return None
    p = Path(p).resolve()
    try:
        return Path(os.path.relpath(p, base)).as_posix()
    except ValueError:  # another drive on Windows
        return str(p)


def save(path, name, data, settings=None, **other):
    """Write a project file. ``other``: the remaining ``PATHS``, and plain values such as crs or layers."""
    path = Path(path)
    base = path.resolve().parent
    doc = {"format": FORMAT, "version": VERSION, "name": name, "data": _rel(data, base)}
    for k, v in other.items():
        doc[k] = _rel(v, base) if k in PATHS else v
    doc["las"] = [[_rel(p, base), bid] for p, bid in (other.get("las") or [])]
    doc["settings"] = settings or {}
    text = json.dumps(doc, indent=2, ensure_ascii=False)
    tmp = path.with_name(path.name + ".tmp")  # a crash while writing must not destroy the last good file
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)
    return path


def load(path):
    """Read a project file. Files that have moved are listed under ``missing``; missing borehole data is an error."""
    path = Path(path)
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise ValueError(f"{path.name} is not a LithoLog project file") from None
    if not isinstance(doc, dict) or doc.get("format") != FORMAT:
        raise ValueError(f"{path.name} is not a LithoLog project file")
    if int(doc.get("version", 1)) > VERSION:
        raise ValueError(f"{path.name} was saved by a newer version of LithoLog Studio")
    base = path.resolve().parent

    def find(text):
        p = Path(str(text).replace("\\", "/"))
        p = p if p.is_absolute() else base / p
        if not p.exists() and (base / p.name).exists():  # the files were moved beside the project
            p = base / p.name
        return p.resolve()

    missing = []
    for k in PATHS:
        if not doc.get(k):
            doc[k] = None
            continue
        p = find(doc[k])
        doc[k] = str(p)
        if not p.exists():
            missing.append(k)
    logs = [(find(p), bid) for p, bid in doc.get("las") or []]
    doc["las"] = [(str(p), bid) for p, bid in logs if p.exists()]
    if not doc["data"] or "data" in missing:
        raise FileNotFoundError(f"Borehole data not found: {doc['data'] or 'none is named in the project file'}")
    for k in missing:
        doc[k + "_missing"], doc[k] = doc[k], None
    doc["missing"] = missing + [p.name for p, _ in logs if not p.exists()]
    if not isinstance(doc.get("settings"), dict):
        doc["settings"] = {}
    return doc
