"""The LithoLog mark: three layers of ground seen from above, with a borehole through the top one."""
from __future__ import annotations

import pathlib
from PySide6.QtCore import QByteArray, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

TOP, MIDDLE, LOW = "#FF9F1C", "#1BBBA8", "#DDEBF8"
NAVY = "#03162B"


def _sheets(cx, cy, half, gap, hole=True) -> str:
    """Three layers seen from above, centred on ``cx``, ``cy``: the lower two show only their near edges."""
    w, h, t = half, half * 0.52, half * 0.30
    out = []
    for k, colour in ((2, LOW), (1, MIDDLE)):
        y = cy + (k - 1) * gap
        out.append(f'<polygon points="{cx - w:.1f},{y:.1f} {cx:.1f},{y + h:.1f} {cx + w:.1f},{y:.1f} {cx + w:.1f},{y + t * 0.55:.1f} '
                   f'{cx:.1f},{y + h + t:.1f} {cx - w:.1f},{y + t * 0.55:.1f}" fill="{colour}" stroke="{colour}"/>')
    y = cy - gap
    out.append(f'<polygon points="{cx:.1f},{y - h:.1f} {cx + w:.1f},{y:.1f} {cx:.1f},{y + h:.1f} {cx - w:.1f},{y:.1f}" fill="{TOP}" stroke="{TOP}"/>')
    if hole:
        out.append(f'<ellipse cx="{cx:.1f}" cy="{y:.1f}" rx="{w * 0.17:.1f}" ry="{h * 0.17:.1f}" fill="{NAVY}" stroke="none"/>')
    return f'<g stroke-width="{half * 0.09:.1f}" stroke-linejoin="round">{"".join(out)}</g>'


def svg(size: int = 256, background: bool = False) -> str:
    """The mark as SVG text, on a navy tile with ``background``."""
    tile = f'<rect x="4" y="4" width="248" height="248" rx="54" fill="{NAVY}"/>' if background else ""
    body = _sheets(128, 118, 82, 42) if background else _sheets(128, 118, 112, 55)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" viewBox="0 0 256 256">\n{tile}{body}</svg>')


def wordmark_svg(dark: bool = True) -> str:
    """Logo with the name, for headers and the README."""
    text, dim = ("#F2F7FC", "#B9C8D8") if dark else ("#0B1B2B", "#56667A")
    mark = svg(256, background=True).split("\n", 1)[1].rsplit("</svg>", 1)[0]
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="820" height="200" viewBox="0 0 820 200">
<g transform="translate(10,10) scale(0.703)">{mark}</g>
<text x="210" y="112" font-family="Inter, Segoe UI, DejaVu Sans, sans-serif" font-size="78" font-weight="700" fill="{text}">LithoLog</text>
<text x="214" y="156" font-family="Inter, Segoe UI, DejaVu Sans, sans-serif" font-size="21" letter-spacing="2.5"
 fill="{dim}">GEOLOGY · HYDROGEOLOGY · 3D MODELS</text>
</svg>"""


def pixmap(size: int = 256, background: bool = False) -> QPixmap:
    r = QSvgRenderer(QByteArray(svg(size, background).encode()))
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    r.render(p)
    p.end()
    return pm


def icon_svg(size: int) -> str:
    """The mark for icons, on its navy tile. Below 64 pixels the layers are larger and the borehole is left out."""
    if size >= 64:
        return svg(size, background=True)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" viewBox="0 0 256 256">\n'
            f'<rect width="256" height="256" rx="46" fill="{NAVY}"/>{_sheets(128, 118, 96, 50, hole=False)}</svg>')


def icon_pixmap(size: int) -> QPixmap:
    r = QSvgRenderer(QByteArray(icon_svg(size).encode()))
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    r.render(p)
    p.end()
    return pm


ICON_SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)


def app_icon() -> QIcon:
    ic = QIcon()
    for s in ICON_SIZES:
        ic.addPixmap(icon_pixmap(s))
    return ic


def _image(pm: QPixmap):
    import io

    import PIL.Image
    from PySide6.QtCore import QBuffer, QIODevice

    buf = QBuffer()
    buf.open(QIODevice.WriteOnly)
    pm.save(buf, "PNG")
    return PIL.Image.open(io.BytesIO(bytes(buf.data()))).convert("RGBA")


def write_assets(folder: str | pathlib.Path = "."):
    """litholog.svg / .png / .ico, the wordmarks and the installer pictures (needs a QGuiApplication)."""
    import PIL.Image

    folder = pathlib.Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "litholog.svg").write_text(svg(256), encoding="utf-8")
    (folder / "litholog_wordmark.svg").write_text(wordmark_svg(True), encoding="utf-8")
    (folder / "litholog_wordmark_light.svg").write_text(wordmark_svg(False), encoding="utf-8")
    icon_pixmap(256).save(str(folder / "litholog.png"))
    images = [_image(icon_pixmap(s)) for s in ICON_SIZES]           # each size drawn for itself, not shrunk
    images[-1].save(folder / "litholog.ico", sizes=[(s, s) for s in ICON_SIZES], append_images=images[:-1])
    for k in (100, 150, 200):                                         # screen scaling in per cent
        side, small = PIL.Image.new("RGB", (164 * k // 100, 314 * k // 100), NAVY), 55 * k // 100
        mark = _image(icon_pixmap(124 * k // 100))
        side.paste(mark, ((side.width - mark.width) // 2, 70 * k // 100), mark)
        side.save(folder / f"installer_side_{k}.bmp")
        corner = PIL.Image.new("RGB", (small, small), "white")
        mark = _image(icon_pixmap(small))
        corner.paste(mark, (0, 0), mark)
        corner.save(folder / f"installer_corner_{k}.bmp")
