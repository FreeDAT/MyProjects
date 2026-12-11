"""Tests de la grille de calcul et de la détection des zones de perte de végétation."""
import sys
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("rasterio")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import ndvi  # noqa: E402


def test_grille_10_m():
    (xmin, ymin, xmax, ymax), (h, w) = ndvi.grille()
    assert 20_000 < xmax - xmin < 25_000 and 20_000 < ymax - ymin < 25_000      # environ 22 km sur 23 km
    assert w == int((xmax - xmin) / 10) and h == int((ymax - ymin) / 10)


def test_zones_touchees_trouve_la_perte():
    _, (h, w) = ndvi.grille()
    diff = np.zeros((h, w), dtype="float32")
    diff[100:150, 200:250] = -0.5                       # une maille de 500 m qui perd sa végétation
    zones = ndvi.zones_touchees(diff, n=1)
    assert zones[0]["variation_ndvi"] == pytest.approx(-0.5)
    assert 5.28 < zones[0]["lon"] < 5.56 and 43.19 < zones[0]["lat"] < 43.40
