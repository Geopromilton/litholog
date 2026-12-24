"""Georeferenced pictures over the ground, and the water table of the 3D model."""

import numpy as np
import pytest
from PIL import Image
from PIL.TiffImagePlugin import ImageFileDirectory_v2

from litholog import load_project
from litholog.horizons import build_horizon_model
from litholog.imagery import load_picture, on_grid
from litholog.model3d import build_model


def _picture():
    a = np.zeros((40, 60, 3), np.uint8)
    a[:20], a[20:] = (200, 0, 0), (0, 0, 200)          # red in the north, blue in the south
    a[:, 30:, 1] = 100                                 # greener in the east
    return a


def test_world_file(tmp_path):
    f = tmp_path / "site.png"
    Image.fromarray(_picture()).save(f)
    with pytest.raises(ValueError, match="where it lies"):
        load_picture(f)
    f.with_suffix(".pgw").write_text("10\n0\n0\n-10\n500005\n1200395\n")
    p = load_picture(f)
    assert p.crs is None
    rgb, ok = on_grid(p, [499000, 500100, 500500], [1200100, 1200300])
    assert ok.tolist() == [[False, True, True]] * 2
    assert rgb[0, 1].tolist() == [0, 0, 200] and rgb[1, 1].tolist() == [200, 0, 0] and rgb[1, 2].tolist() == [200, 100, 0]


def test_geotiff_in_another_system(tmp_path):
    from pyproj import Transformer

    f = tmp_path / "site.tif"
    d = ImageFileDirectory_v2()
    d[33550] = (0.001, 0.001, 0.0)
    d[33922] = (0.0, 0.0, 0.0, 77.0, 11.04, 0.0)
    d[34735] = (1, 1, 0, 2, 1024, 0, 1, 2, 2048, 0, 1, 4326)
    d.tagtype.update({33550: 12, 33922: 12, 34735: 3})
    Image.fromarray(_picture()).save(f, tiffinfo=d)
    p = load_picture(f)
    assert p.crs.to_epsg() == 4326 and p.affine[4:] == pytest.approx((77.0005, 11.0395))
    x, y = Transformer.from_crs(4326, 32643, always_xy=True).transform([77.01, 77.05], [11.03, 11.01])
    for crs in ("EPSG:32643", None):                   # without a system: UTM of the picture's zone
        rgb, ok = on_grid(p, x, [y[1], y[0]], crs)
        assert ok.all() and rgb[1, 0].tolist() == [200, 0, 0] and rgb[0, 1].tolist() == [0, 100, 200]


def test_large_picture_is_reduced_in_place(tmp_path, monkeypatch):
    from litholog import imagery

    monkeypatch.setattr(imagery, "LARGEST", 30)
    f = tmp_path / "site.png"
    Image.fromarray(_picture()).save(f)
    f.with_suffix(".pgw").write_text("10\n0\n0\n-10\n500005\n1200395\n")
    p = load_picture(f)
    assert p.rgb.shape[:2] == (20, 30)
    c, r = p.pixel(500000, 1200400)                   # the outer corner stays the outer corner
    assert (float(c), float(r)) == pytest.approx((-0.5, -0.5))


@pytest.mark.parametrize("build", [build_horizon_model, build_model])
def test_water_table_of_the_model(build):
    from litholog.studio.mainwindow import DEMO

    p = load_project(DEMO)
    m = build(p, 100)
    assert m.water_table.shape == m.ground.shape
    assert (m.water_table <= m.ground + 1e-9).all()
    for bh in p:
        if np.isfinite(bh.latest_water_level):
            i, j = np.abs(m.x - bh.x).argmin(), np.abs(m.y - bh.y).argmin()
            assert m.water_table[j, i] == pytest.approx(bh.elevation - bh.latest_water_level, abs=3)
