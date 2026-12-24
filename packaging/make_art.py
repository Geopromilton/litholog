"""Draws the pictures of the start page: a block of invented ground, and the navy contour background.

Everything is computed here, so the art is LithoLog's own. Run it with a display (or xvfb-run):
    python packaging/make_art.py
"""

from pathlib import Path

import numpy as np
import pyvista as pv
from PIL import Image
from scipy.ndimage import gaussian_filter, map_coordinates, zoom
from scipy.spatial import cKDTree

OUT = Path(__file__).resolve().parents[1] / "litholog" / "studio" / "art"
LX, LY, DEEP = 10.0, 5.6, 1.72              # size of the block
rng = np.random.default_rng(11)


def noise(shape, cells, octaves=5, fall=0.5, seed=0):
    """Smooth noise from -1 to 1 (fractal sum of interpolated random grids)."""
    r = np.random.default_rng(seed)
    out, amp = np.zeros(shape), 1.0
    for k in range(octaves):
        n = (int(cells[0] * 2 ** k) + 4, int(cells[1] * 2 ** k) + 4)
        g = r.standard_normal(n)
        yy = np.linspace(1, n[0] - 3, shape[0])
        xx = np.linspace(1, n[1] - 3, shape[1])
        out += amp * map_coordinates(g, np.meshgrid(yy, xx, indexing="ij"), order=3)
        amp *= fall
    return out / np.abs(out).max()


def mix(a, b, t):
    return a + (b - a) * np.clip(t, 0, 1)[..., None]


def rgb(text):
    return np.array([int(text[k:k + 2], 16) for k in (1, 3, 5)], float) / 255


NY, NX = 1500, 2680
x, y = np.linspace(0, LX, NX), np.linspace(0, LY, NY)
X, Y = np.meshgrid(x, y)

# -- shape of the ground: hills behind, a ridge on the right, a river in a valley ------------------
river = 2.55 + 0.75 * np.sin(X * 0.95 + 0.4) + 0.28 * np.sin(X * 2.3 + 1.0) - 0.10 * (X - 5)
dr = np.abs(Y - river) / np.sqrt(1 + (0.71 * np.cos(X * 0.95 + 0.4)) ** 2)
ridge = np.exp(-(((X - 7.9) / 1.25) ** 2 + ((Y - 5.0) / 0.95) ** 2)) + 0.62 * np.exp(-(((X - 5.4) / 1.1) ** 2 + ((Y - 5.7) / 0.7) ** 2)) \
    + 0.45 * np.exp(-(((X - 9.8) / 0.8) ** 2 + ((Y - 3.9) / 0.9) ** 2))
rough = noise((NY, NX), (5, 9), 7, 0.52, 3)
folds = 1 - np.abs(noise((NY, NX), (4, 8), 6, 0.55, 8))
big = 0.10 * noise((NY, NX), (2, 3), 3, 0.5, 5) + 1.05 * ridge * (0.45 + 0.62 * folds ** 1.7) + 0.035 * rough
flat = np.clip(1 - ridge * 2.4, 0, 1)
ground = big - 0.10 * np.exp(-(dr / 0.35) ** 2) * flat - 0.03 * np.exp(-(dr / 0.09) ** 2)

# -- what grows on it --------------------------------------------------------------------------------
slope = np.hypot(*np.gradient(gaussian_filter(ground, 6), y[1] - y[0], x[1] - x[0]))
seeds = np.c_[rng.uniform(-0.3, LX + 0.3, 420), rng.uniform(-0.3, LY + 0.3, 420)]
warp = 0.07 * noise((NY, NX), (6, 11), 3, 0.5, 21), 0.07 * noise((NY, NX), (6, 11), 3, 0.5, 22)
turn = 0.5
P = np.c_[((X + warp[0]) * np.cos(turn) + (Y + warp[1]) * np.sin(turn)).ravel(), (-(X + warp[0]) * np.sin(turn) + (Y + warp[1]) * np.cos(turn)).ravel()]
S = np.c_[seeds[:, 0] * np.cos(turn) + seeds[:, 1] * np.sin(turn), -seeds[:, 0] * np.sin(turn) + seeds[:, 1] * np.cos(turn)]
dist, who = cKDTree(S).query(P, k=2, p=1, workers=-1)
hedge = ((dist[:, 1] - dist[:, 0]) < 0.022).reshape(NY, NX)
who = who[:, 0].reshape(NY, NX)
crops = np.array([rgb(c) for c in ("#8FB04E", "#A9BC5C", "#6E9A3E", "#C9BE6E", "#5E8A3A", "#B9A85A", "#7FA548", "#93A94F", "#D2C481", "#4F7F36")])
field = crops[rng.integers(0, len(crops), len(seeds))][who] * (0.92 + 0.12 * rng.random(len(seeds)))[who][..., None]
rows = np.sin((X * np.cos(who * 1.7) + Y * np.sin(who * 1.7)) * 2 * np.pi / 0.045)
field = field * (1 + 0.045 * rows)[..., None]

wood = noise((NY, NX), (7, 13), 4, 0.55, 31) + 1.9 * np.clip(ridge, 0, 0.55) + 0.55 * np.exp(-((dr - 0.17) / 0.10) ** 2) - 0.62
wood = (wood > 0) & (dr > 0.085)
trees = np.zeros((NY, NX))
spots = rng.uniform(0, 1, (52000, 2)) * [NY - 1, NX - 1]
spots = spots[wood[spots[:, 0].astype(int), spots[:, 1].astype(int)] | (hedge[spots[:, 0].astype(int), spots[:, 1].astype(int)])]
high = gaussian_filter(ground, 8)
for r0 in (4, 5, 6, 7):                                              # round crowns of four sizes
    yy, xx = np.mgrid[-r0:r0 + 1, -r0:r0 + 1]
    crown = np.sqrt(np.clip(1 - (yy ** 2 + xx ** 2) / (r0 + 0.4) ** 2, 0, None)) * r0 * 0.0052
    for a, b in spots[r0 % 4::4].astype(int):
        if high[a, b] > 0.86 or dr[a, b] < 0.08:
            continue
        a0, a1, b0, b1 = max(a - r0, 0), min(a + r0 + 1, NY), max(b - r0, 0), min(b + r0 + 1, NX)
        part = crown[a0 - a + r0:a1 - a + r0, b0 - b + r0:b1 - b + r0]
        trees[a0:a1, b0:b1] = np.maximum(trees[a0:a1, b0:b1], part)

colour = field
soilgreen = mix(np.broadcast_to(rgb("#5F8A3C"), field.shape), np.broadcast_to(rgb("#8C9A4E"), field.shape), 0.5 + 0.5 * rough)
colour = mix(colour, soilgreen, np.clip((slope - 0.22) * 8, 0, 1) + np.clip(ridge * 3 - 0.8, 0, 1))
rock = mix(np.broadcast_to(rgb("#8E8674"), field.shape), np.broadcast_to(rgb("#C2BBA9"), field.shape), 0.5 + 0.8 * noise((NY, NX), (30, 50), 4, 0.6, 41))
colour = mix(colour, rock, np.clip((ground - 0.72) * 4 + 1.2 * noise((NY, NX), (12, 20), 4, 0.55, 42) * np.clip(ridge * 2, 0, 1), 0, 1) * (ridge > 0.3))
leaf = mix(np.broadcast_to(rgb("#27481F"), field.shape), np.broadcast_to(rgb("#5C8433"), field.shape), 0.5 + 0.7 * noise((NY, NX), (90, 160), 2, 0.6, 51))
colour = np.where((trees > 0)[..., None], leaf, colour)
road = np.abs(Y - (1.15 + 0.35 * np.sin(X * 0.7 + 2) + 0.05 * X)) < 0.012
colour[road & (trees < 0.004)] = rgb("#DDD6C2")
bank = np.clip(1 - np.abs(dr - 0.085) / 0.02, 0, 1)
colour = mix(colour, np.broadcast_to(rgb("#CDBF95"), field.shape), bank * 0.8)
water = np.clip((0.078 - dr) / 0.012, 0, 1)
colour = mix(colour, mix(np.broadcast_to(rgb("#2C7FA8"), field.shape), np.broadcast_to(rgb("#58B0CF"), field.shape), 0.5 + 0.5 * noise((NY, NX), (40, 8), 3, 0.5, 61)), water)

# -- light: slope towards the sun, cast shadows and hollows -----------------------------------------
top = ground + trees
gy, gx = np.gradient(top, y[1] - y[0], x[1] - x[0])
sun = np.array([-0.62, 0.42, 0.66])
sun /= np.linalg.norm(sun)
lit = np.clip((-gx * sun[0] - gy * sun[1] + sun[2]) / np.sqrt(1 + gx ** 2 + gy ** 2), 0, 1)
shade, step = np.zeros((NY, NX)), x[1] - x[0]
flatlen = np.hypot(sun[0], sun[1])
for k in range(2, 150, 2):
    i, j = int(round(k * sun[1] / flatlen)), int(round(k * sun[0] / flatlen))
    seen = np.full((NY, NX), -9.0)
    a = top[max(i, 0):NY + min(i, 0), max(j, 0):NX + min(j, 0)]
    seen[max(-i, 0):NY + min(-i, 0), max(-j, 0):NX + min(-j, 0)] = a
    shade = np.maximum(shade, np.clip((seen - top - k * step * sun[2] / flatlen) / 0.02, 0, 1))
shade = gaussian_filter(shade, 0.8)
hollow = np.clip((gaussian_filter(top, 14) - top) * 16, 0, 0.5)
light = (0.40 + 0.95 * lit * (1 - 0.72 * shade)) * (1 - hollow)
light = np.where(water > 0.5, 0.93, light)
warm = mix(np.broadcast_to(np.array([0.86, 0.95, 1.12]), field.shape), np.broadcast_to(np.array([1.06, 1.01, 0.92]), field.shape), light - 0.35)
colour = np.clip(colour * light[..., None] * warm * 1.05, 0, 1) ** 0.94


# -- the cut faces: layers with their own grain -----------------------------------------------------
def face(along, surface, seed, n=1100):
    """Picture of a cut face from the ground down to the base; ``along`` runs along the wall."""
    m = len(along)
    depth = np.linspace(0, 1, n)[:, None]
    z = surface[None, :] * (1 - depth) + (-DEEP) * depth
    s = np.broadcast_to(along[None, :], z.shape)
    bump = lambda a, f, p: a * (np.sin(along * f + p) + 0.5 * np.sin(along * f * 2.3 + p * 1.7))[None, :]  # noqa: E731
    base = gaussian_filter(np.minimum(surface, 0.35), 60)[None, :]
    tops = [base * 0.9 - 0.13 + bump(0.018, 1.9, 1), base * 0.62 - 0.48 + bump(0.05, 0.9, 2), base * 0.4 - 0.80 + bump(0.055, 1.1, 0.4),
            base * 0.2 - 1.24 + bump(0.06, 0.8, 3)]
    fine = noise((n, m), (90, 90 * m / n), 3, 0.6, seed)
    mid = noise((n, m), (14, 14 * m / n), 4, 0.55, seed + 1)
    seam = noise((n, m), (26, 5 * m / n), 4, 0.55, seed + 2)
    pts = np.random.default_rng(seed).uniform([0, 0], [n, m], (2600, 2))
    q = np.indices((n, m)).reshape(2, -1).T.astype(float)
    q[:, 0] += 9 * mid.ravel()
    q[:, 1] += 9 * fine.ravel()
    d, _ = cKDTree(pts).query(q, k=2, workers=-1)
    crack = np.clip(1 - (d[:, 1] - d[:, 0]) / 2.0, 0, 1).reshape(n, m)
    d1 = d[:, 0].reshape(n, m)
    big = np.random.default_rng(seed + 9).uniform([0, 0], [n, m], (330, 2))
    d, _ = cKDTree(big).query(q * [1.0, 0.8], k=2, workers=-1)
    joint = np.clip(1 - (d[:, 1] - d[:, 0]) / 2.6, 0, 1).reshape(n, m)
    img = np.empty((n, m, 3))

    def put(where, a, b, t):
        img[where] = mix(np.broadcast_to(rgb(a), img.shape), np.broadcast_to(rgb(b), img.shape), t)[where]
    band = np.sin((z * 1.0 - (tops[0] + tops[1]) / 2) * 75 + 4 * mid)
    put(np.ones((n, m), bool), "#A5472B", "#CB6A43", 0.5 + 0.5 * mid + 0.25 * fine)                               # red soil
    put(z < tops[0], "#CC8440", "#E9B06A", 0.5 + 0.35 * band + 0.3 * fine - 0.25 * (seam > 0.35))                   # weathered rock
    put(z < tops[1], "#D9CDB0", "#F3EAD2", 0.55 + 0.4 * mid - 0.9 * ((d1 < 3.2) & (fine > -0.2)))                   # limestone, dotted
    put(z < tops[2], "#4F8C8A", "#82B9B2", 0.5 + 0.45 * mid + 0.2 * fine - 0.9 * joint)                             # fractured, water-bearing
    put(z < tops[3], "#4A4F5C", "#757B88", 0.5 + 0.45 * mid + 0.35 * fine - 0.75 * crack * (mid > -0.15))           # basement
    for t in tops:
        img *= (1 - 0.55 * np.clip(1 - np.abs(z - t) / 0.012, 0, 1))[..., None]
    img *= (1 - 0.35 * np.clip(1 - (surface[None, :] - z) / 0.05, 0, 1))[..., None]                                # turf shadow
    img *= (1.04 - 0.24 * depth)[..., None]
    return np.clip(img, 0, 1), tops


def wall(path, surface, seed, gain):
    """The mesh of a face with its picture. ``path``: x, y along the wall."""
    along = np.r_[0, np.cumsum(np.hypot(*np.diff(path, axis=0).T))]
    img, tops = face(along, surface, seed)
    n = 60
    d = np.linspace(0, 1, n)[:, None]
    zz = surface[None, :] * (1 - d) - DEEP * d
    g = pv.StructuredGrid(np.broadcast_to(path[None, :, 0], zz.shape).copy()[..., None], np.broadcast_to(path[None, :, 1], zz.shape).copy()[..., None], zz[..., None])
    u, v = np.meshgrid(np.linspace(0, 1, len(along)), 1 - d[:, 0])
    g.active_texture_coordinates = np.c_[u.ravel(order="F"), v.ravel(order="F")]
    t = pv.Texture((np.clip(img * gain, 0, 1) * 255).astype(np.uint8))
    t.interpolate = t.mipmap = True
    return g, t


p = pv.Plotter(off_screen=True, window_size=(3000, 1700), lighting="none")
k = 2
g = pv.StructuredGrid(X[::k, ::k], Y[::k, ::k], top[::k, ::k])
u, v = np.meshgrid(np.linspace(0, 1, NX)[::k], np.linspace(0, 1, NY)[::k])
g.active_texture_coordinates = np.c_[u.ravel(order="F"), v.ravel(order="F")]
t = pv.Texture((colour[::-1] * 255).astype(np.uint8))
t.interpolate = t.mipmap = True
p.add_mesh(g, texture=t, lighting=False)
front = np.c_[x, np.zeros(NX)]
left = np.c_[np.zeros(NY), y][::-1]
for path, line, seed, gain in ((front, ground[0], 71, 0.97), (left, ground[::-1, 0], 91, 1.16)):
    m, t = wall(path, line, seed, gain)
    p.add_mesh(m, texture=t, lighting=False)
for xx, yy, deep in ((0.0, 3.7, 1.45), (0.0, 1.35, 1.1), (1.75, 0.0, 1.55), (4.9, 0.0, 1.15), (8.1, 0.0, 1.5)):
    z0 = ground[min(int(yy / LY * NY), NY - 1), min(int(xx / LX * NX), NX - 1)]
    off = (-0.03, 0) if xx == 0 else (0, -0.03)
    at = np.array([xx + off[0], yy + off[1], 0])
    p.add_mesh(pv.Tube(pointa=at + [0, 0, z0 + 0.1], pointb=at + [0, 0, z0 - deep], radius=0.024, n_sides=24), color="#FFFFFF", lighting=False)
    for r0, h, c in ((0.125, 0.05, "#C97400"), (0.115, 0.07, "#FFA51F"), (0.055, 0.075, "#FFE3AE")):
        p.add_mesh(pv.Cylinder(center=at + [0, 0, z0 + 0.075], direction=(0, 0, 1), radius=r0, height=h, resolution=48), color=c, lighting=False)
p.camera_position = [(-5.6, -14.2, 6.0), (LX / 2 - 0.15, LY / 2, -0.55), (0, 0, 1)]
p.camera.view_angle = 27
p.enable_anti_aliasing("ssaa")
img = p.screenshot(return_img=True, transparent_background=True)
p.close()
im = Image.fromarray(img).convert("RGBA")
im = im.crop(im.getbbox())
im = im.resize((1500, round(im.height * 1500 / im.width)), Image.LANCZOS)
OUT.mkdir(parents=True, exist_ok=True)
im.save(OUT / "start_block.png", optimize=True)

# -- navy background with faint contour lines --------------------------------------------------------
h = zoom(noise((280, 900), (3, 8), 4, 0.45, 101), 2.4, order=3)
h = (h - h.min()) / np.ptp(h) * 26
near = np.abs(h - np.round(h)) / np.maximum(np.hypot(*np.gradient(h)), 1e-4)
lines = np.clip(1.15 - near, 0, 1)
navy = np.array([3, 22, 43], float)
back = navy + lines[..., None] * np.array([12, 34, 54]) * 0.75
Image.fromarray(np.clip(back, 0, 255).astype(np.uint8)).save(OUT / "start_back.png", optimize=True)
print(im.size, [f.name + f" {f.stat().st_size // 1024} kB" for f in OUT.iterdir()])
