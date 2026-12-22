"""Make sure Windows has the OpenGL that the 3D view needs.

VTK needs OpenGL 3.2. A PC without a graphics driver, some virtual machines and some remote-desktop sessions
offer only Microsoft's OpenGL 1.1. Qt then turns to its own renderer, VTK does not, and the program ends without a message. Here the version is asked
first. Where it is too old the program starts itself again with the software renderer (Mesa) that comes with
Qt: slower, but every tool works. ``--software-graphics`` asks for it directly.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

FLAG = "--software-graphics"
NEEDED = (3, 2)


def driver_version() -> tuple[int, int] | None:
    """OpenGL version of the installed driver, or None where it can't be asked (then nothing is changed)."""
    if sys.platform != "win32":
        return None
    import ctypes as C
    from ctypes import wintypes as W

    class PixelFormat(C.Structure):
        _fields_ = [("nSize", W.WORD), ("nVersion", W.WORD), ("dwFlags", W.DWORD), ("iPixelType", C.c_ubyte),
                    ("cColorBits", C.c_ubyte), ("other", C.c_ubyte * 13), ("cDepthBits", C.c_ubyte),
                    ("cStencilBits", C.c_ubyte), ("rest", C.c_ubyte * 3), ("masks", W.DWORD * 3)]

    user, gdi, gl = C.WinDLL("user32"), C.WinDLL("gdi32"), C.WinDLL("opengl32")
    P = C.c_void_p
    user.CreateWindowExW.restype = P
    user.CreateWindowExW.argtypes = [W.DWORD, W.LPCWSTR, W.LPCWSTR, W.DWORD] + [C.c_int] * 4 + [P] * 4
    user.GetDC.restype, user.GetDC.argtypes = P, [P]
    user.ReleaseDC.argtypes, user.DestroyWindow.argtypes = [P, P], [P]
    gdi.ChoosePixelFormat.argtypes = [P, C.POINTER(PixelFormat)]
    gdi.SetPixelFormat.argtypes = [P, C.c_int, C.POINTER(PixelFormat)]
    gl.wglCreateContext.restype, gl.wglCreateContext.argtypes = P, [P]
    gl.wglMakeCurrent.argtypes, gl.wglDeleteContext.argtypes = [P, P], [P]
    gl.glGetString.restype, gl.glGetString.argtypes = C.c_char_p, [C.c_uint]

    win = user.CreateWindowExW(0, "STATIC", "", 0, 0, 0, 8, 8, None, None, None, None)
    if not win:
        return None
    dc = user.GetDC(win)
    ctx = None
    try:
        # draw to window, support OpenGL, double buffer; RGBA
        pf = PixelFormat(nSize=C.sizeof(PixelFormat), nVersion=1, dwFlags=0x4 | 0x20 | 0x1, cColorBits=32, cDepthBits=24)
        n = gdi.ChoosePixelFormat(dc, C.byref(pf))
        if not n or not gdi.SetPixelFormat(dc, n, C.byref(pf)):
            return (0, 0)
        ctx = gl.wglCreateContext(dc)
        if not ctx or not gl.wglMakeCurrent(dc, ctx):
            return (0, 0)
        text = (gl.glGetString(0x1F02) or b"0.0").decode("ascii", "replace")       # GL_VERSION
        major, minor = (text.split()[0].split(".") + ["0"])[:2]
        return int(major), int(minor)
    except ValueError:
        return None
    finally:
        gl.wglMakeCurrent(None, None)
        if ctx:
            gl.wglDeleteContext(ctx)
        user.ReleaseDC(win, dc)
        user.DestroyWindow(win)


def _software_library() -> Path | None:
    """The software renderer under the name Windows looks for: opengl32.dll."""
    packed = Path(getattr(sys, "_MEIPASS", "")) / "software_gl" / "opengl32.dll"
    if getattr(sys, "_MEIPASS", None) and packed.exists():
        return packed
    try:
        import PySide6
    except ImportError:
        return None
    source = Path(PySide6.__path__[0]) / "opengl32sw.dll"
    if not source.exists():
        return None
    from ..paths import app_data_dir

    target = app_data_dir() / "software_gl" / "opengl32.dll"
    if not target.exists() or target.stat().st_size != source.stat().st_size:
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
    return target


def prepare(argv: list[str], note=lambda text: None, script: list[str] | None = None) -> int | None:
    """Call before anything loads VTK. None: carry on. A number: a second copy did the work, exit with it.
    ``script`` starts the program from source (default: ``-m litholog.studio``)."""
    if sys.platform != "win32":
        return None
    if FLAG in argv:
        argv.remove(FLAG)
        lib = _software_library()
        if lib is None:
            note("software graphics asked for, but the library is missing")
            return None
        import ctypes

        # Without these Mesa offers OpenGL 3.0 to a program that does not name a version. It can do 3.3.
        os.environ.setdefault("MESA_GL_VERSION_OVERRIDE", "3.3")
        os.environ.setdefault("MESA_GLSL_VERSION_OVERRIDE", "330")
        ctypes.WinDLL(str(lib))          # loaded first, so VTK gets this one
        # Qt would otherwise load its own copy under another name, and a context made by one copy
        # crashes the other. "desktop" makes Qt ask for opengl32.dll, which is now this one.
        os.environ["QT_OPENGL"] = "desktop"
        from PySide6.QtGui import QSurfaceFormat

        f = QSurfaceFormat()
        f.setVersion(3, 2)
        f.setProfile(QSurfaceFormat.OpenGLContextProfile.CoreProfile)
        f.setDepthBufferSize(24)
        f.setStencilBufferSize(8)
        QSurfaceFormat.setDefaultFormat(f)
        note(f"software graphics: {lib}")
        return None
    try:
        version = driver_version()
    except (OSError, AttributeError) as e:
        note(f"OpenGL version not known: {e}")
        return None
    note(f"OpenGL of the driver: {version}")
    if version is None or version >= NEEDED or _software_library() is None:
        return None
    script = [] if getattr(sys, "frozen", False) else script or ["-m", "litholog.studio"]
    return subprocess.call([sys.executable, *script, *argv, FLAG])
