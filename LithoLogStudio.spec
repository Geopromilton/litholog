# PyInstaller spec for LithoLog Studio (one-folder build).
# Build with:  powershell -ExecutionPolicy Bypass -File build_exe.ps1
from PyInstaller.utils.hooks import collect_all, collect_submodules

datas = [("litholog/data", "litholog/data"), ("litholog/fonts", "litholog/fonts")]
binaries = []
hiddenimports = collect_submodules("litholog")

for pkg in ("pyvista", "pyvistaqt", "qtawesome", "pyproj", "skimage", "scipy.spatial.transform"):
    try:
        d, b, h = collect_all(pkg)
    except Exception:
        continue
    datas += d
    binaries += b
    hiddenimports += h

# Qt's software renderer, for PCs without an OpenGL 3.2 driver (see litholog/studio/graphics.py)
import shutil
from pathlib import Path

import PySide6

software = Path(PySide6.__path__[0]) / "opengl32sw.dll"
if software.exists():
    renamed = Path(workpath) / "software_gl" / "opengl32.dll"
    renamed.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(software, renamed)
    datas.append((str(renamed), "software_gl"))     # as data, so that it is never loaded by accident

a = Analysis(
    ["litholog_studio_entry.py"],
    pathex=["."],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=["streamlit", "tkinter", "IPython", "pytest", "kaleido"],
    noarchive=False,
)
pyz = PYZ(a.pure)

# What Windows shows in the file's Properties
import re

version = re.search(r"__version__ = '([\d.]+)'", Path("litholog/__init__.py").read_text(encoding="utf-8")).group(1)
four = tuple(int(n) for n in (version + ".0.0.0").split(".")[:4])
info = None
try:
    from PyInstaller.utils.win32.versioninfo import (FixedFileInfo, StringFileInfo, StringStruct, StringTable, VarFileInfo,
                                                     VarStruct, VSVersionInfo)

    info = VSVersionInfo(ffi=FixedFileInfo(filevers=four, prodvers=four), kids=[
        StringFileInfo([StringTable("040904B0", [
            StringStruct("CompanyName", "LithoLog"), StringStruct("FileDescription", "LithoLog Studio"),
            StringStruct("FileVersion", version), StringStruct("ProductName", "LithoLog Studio"),
            StringStruct("ProductVersion", version), StringStruct("OriginalFilename", "LithoLogStudio.exe"),
            StringStruct("LegalCopyright", "Open source, MIT licence")])]),
        VarFileInfo([VarStruct("Translation", [1033, 1200])])])
except ImportError:      # not on Windows
    pass

exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="LithoLogStudio", console=False,
          icon="packaging/litholog.ico", version=info)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="LithoLogStudio")
