"""Start LithoLog Studio."""

from __future__ import annotations

import os
import sys
import time
import traceback

from ..paths import crash_log_path, debug_log_path


def _note(msg: str):
    try:
        with open(debug_log_path(), "a", encoding="utf-8") as f:
            f.write(f"[{time.strftime('%H:%M:%S')}] {msg}\n")
    except OSError:
        pass


def _splash():
    from PySide6.QtGui import QColor, QFont, QPainter, QPixmap

    from .. import __version__
    from . import theme
    from .logo import pixmap

    pm = QPixmap(520, 310)
    pm.fill(QColor(theme.BG))
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.fillRect(0, 0, 520, 6, QColor(theme.ACCENT))
    p.drawPixmap(42, 40, pixmap(72))
    f = QFont("Inter", 24)
    f.setBold(True)
    p.setFont(f)
    p.setPen(QColor(theme.TEXT))
    p.drawText(130, 85, "LithoLog")
    w = p.fontMetrics().horizontalAdvance("LithoLog")
    p.setPen(QColor(theme.ACCENT))
    p.drawText(140 + w, 85, "Studio")
    p.setPen(QColor(theme.TEXT_DIM))
    p.setFont(QFont("Inter", 11))
    p.drawText(42, 162, "Borehole logs, sections, maps and 3D geological models")
    p.drawText(42, 186, "Hydrogeology, geochemistry, geotechnics and mining")
    p.drawText(42, 285, f"Version {__version__}, open source (MIT)")
    p.end()
    return pm


def main(argv: list[str] | None = None) -> int:
    """Open the window; ``argv`` may name a borehole data file or a .litholog project."""
    args = list(sys.argv[1:] if argv is None else argv)
    _note("start")
    from .graphics import prepare

    code = prepare(args, _note)
    if code is not None:
        return code
    try:
        os.environ.setdefault("QT_API", "pyside6")
        from PySide6.QtCore import QTimer
        from PySide6.QtWidgets import QApplication, QSplashScreen

        from . import theme
        from .logo import app_icon

        if sys.platform == "win32":          # its own button and logo on the taskbar
            import ctypes

            try:
                ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("LithoLog.Studio")
            except (AttributeError, OSError):
                pass
        app = QApplication.instance() or QApplication([sys.argv[0]])
        app.setApplicationName("LithoLog Studio")
        app.setOrganizationName("LithoLog")
        theme.apply(app, theme.saved_mode())
        app.setWindowIcon(app_icon())
        splash = QSplashScreen(_splash())
        splash.show()
        app.processEvents()

        from .mainwindow import MainWindow

        w = MainWindow()
        w.show()
        splash.finish(w)
        _note("window shown")
        if args and not args[0].startswith("-"):
            path = args[0]
            is_project = path.lower().endswith((".litholog", ".llproj"))
            QTimer.singleShot(200, lambda: w.load_project_file(path) if is_project else w.load(path))
        return app.exec()
    except Exception:  # noqa: BLE001 - a start-up failure must be shown, not lost with the console
        text = traceback.format_exc()
        _note(text)
        try:
            crash_log_path().write_text(text, encoding="utf-8")
            from PySide6.QtWidgets import QApplication, QMessageBox

            QApplication.instance() or QApplication([sys.argv[0]])
            QMessageBox.critical(None, "LithoLog Studio", f"The program could not start:\n\n{text}")
        except Exception:  # noqa: BLE001
            print(text, file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
