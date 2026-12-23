"""The LithoLog mark: an isometric block of strata (with a water-bearing layer)
pierced by an amber borehole - a 3D lithology model in one glyph."""
from __future__ import annotations

import pathlib
from PySide6.QtCore import QByteArray, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

_BANDS = [
    (0.1, "#A67C52", "#8C6642"),
    (0.2, "#E8C9A6", "#CDB08E"),
    (0.26, "#CFC3E6", "#B3A7CB"),
    (0.1, "#3F9BE0", "#2F7FBF"),
    (0.34, "#B98B80", "#9C7268"),
]


def svg(size: int = 256, background: bool = False) -> str:
    """Square app icon as SVG text."""
    top = [(128, 44), (212, 92), (128, 140), (44, 92)]
    h = 92
    parts = []
    y = 0
    for frac, cl, cr in _BANDS:
        b = y + frac * h
        a = y
        parts.append(
            f'<polygon points="44,{92 + a:.1f} 128,{140 + a:.1f} 128,{140 + b:.1f} 44,{92 + b:.1f}" fill="{cl}"/>'
        )
        parts.append(
            f'<polygon points="128,{140 + a:.1f} 212,{92 + a:.1f} 212,{92 + b:.1f} 128,{140 + b:.1f}" fill="{cr}"/>'
        )
        y = b
    pts = " ".join(f"{x},{y}" for x, y in top)
    bg = (
        '<defs><linearGradient id="g" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#2E3440"/><stop offset="1" stop-color="#171A20"/></linearGradient></defs><rect x="6" y="6" width="244" height="244" rx="52" fill="url(#g)"/>'
        if background
        else ""
    )
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" viewBox="0 0 256 256">
{bg}
<g stroke="none">
{''.join(parts)}
<polygon points="{pts}" fill="#D9BE93"/>
<polygon points="128,140 128,{140 + h:.0f}" />
</g>
<g fill="none" stroke="#1B1F26" stroke-opacity="0.35" stroke-width="2" stroke-linejoin="round">
<polygon points="{pts}"/>
<polyline points="44,92 44,{92 + h:.0f} 128,{140 + h:.0f} 212,{92 + h:.0f} 212,92"/>
<line x1="128" y1="140" x2="128" y2="{140 + h:.0f}"/>
</g>
<line x1="128" y1="18" x2="128" y2="92" stroke="#F0A43A" stroke-width="9" stroke-linecap="round"/>
<ellipse cx="128" cy="92" rx="13" ry="7.5" fill="#F0A43A"/>
<ellipse cx="128" cy="92" rx="5.5" ry="3.2" fill="#1B1F26"/>
</svg>"""


def wordmark_svg(dark: bool = True) -> str:
    """Logo with the name, for headers and the README."""
    text, dim = ("#E6E9EE", "#9AA3AF") if dark else ("#1E2530", "#5F6B7A")
    mark = svg(256, background=True).split("\n", 1)[1].rsplit("</svg>", 1)[0]
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="820" height="200" viewBox="0 0 820 200">
<g transform="translate(10,10) scale(0.703)">{mark}</g>
<text x="210" y="112" font-family="Inter, Segoe UI, DejaVu Sans, sans-serif" font-size="78" font-weight="700"
 fill="{text}">Litho<tspan fill="#F0A43A">Log</tspan></text>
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
    """The mark for icons: it fills the square, and below 64 pixels it has fewer, stronger layers."""
    if size >= 64:
        body = svg(size).split("\n", 1)[1]
        return f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" viewBox="12 10 232 232">\n{body}'
    bands = [(0.30, "#C99C5F", "#A67B45"), (0.30, "#B9A6E0", "#927FBE"), (0.18, "#2F95E6", "#1F74BC"), (0.22, "#A9695B", "#874E42")]
    parts, y = [], 0.0
    for frac, left, right in bands:
        a, y = y, y + frac * 118
        parts.append(f'<polygon points="16,{76 + a:.1f} 128,{136 + a:.1f} 128,{136 + y:.1f} 16,{76 + y:.1f}" fill="{left}"/>'
                     f'<polygon points="128,{136 + a:.1f} 240,{76 + a:.1f} 240,{76 + y:.1f} 128,{136 + y:.1f}" fill="{right}"/>')
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" viewBox="4 0 248 258">{"".join(parts)}'
            '<polygon points="128,16 240,76 128,136 16,76" fill="#EBCB95"/>'
            '<polygon points="128,16 240,76 240,194 128,254 16,194 16,76" fill="none" stroke="#3A2E26" stroke-width="7" '
            'stroke-linejoin="round"/>'
            '<line x1="128" y1="8" x2="128" y2="78" stroke="#E8850C" stroke-width="26" stroke-linecap="round"/></svg>')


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
        side, small = PIL.Image.new("RGB", (164 * k // 100, 314 * k // 100), "#1E232C"), 55 * k // 100
        mark = _image(icon_pixmap(124 * k // 100))
        side.paste(mark, ((side.width - mark.width) // 2, 70 * k // 100), mark)
        side.save(folder / f"installer_side_{k}.bmp")
        corner = PIL.Image.new("RGB", (small, small), "white")
        mark = _image(icon_pixmap(small))
        corner.paste(mark, (0, 0), mark)
        corner.save(folder / f"installer_corner_{k}.bmp")
