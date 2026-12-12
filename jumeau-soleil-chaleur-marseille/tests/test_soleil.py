import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import soleil  # noqa: E402


def test_position_du_soleil():
    # 21 mars, midi solaire à Marseille (5,38° E) : vers 11 h 52 UTC, soleil plein sud à environ 47° de hauteur
    t = pd.DatetimeIndex([pd.Timestamp("2025-03-21 11:52", tz="UTC")])
    az, el = soleil.position_soleil(t, 43.3, 5.38)
    assert abs(az[0] - 180) < 3 and abs(el[0] - (90 - 43.3)) < 1.5
    t = pd.DatetimeIndex([pd.Timestamp("2025-06-21 11:52", tz="UTC")])
    assert abs(soleil.position_soleil(t, 43.3, 5.38)[1][0] - (90 - 43.3 + 23.44)) < 1.5


def test_horizon_et_ombre_d_un_mur():
    dsm = np.zeros((60, 60))
    dsm[20, :] = 10.0                                   # mur de 10 m, 10 m au nord du point (30, 30)
    hor = soleil.horizons(dsm, dsm + 0.0, 8, 100.0, 1.0)
    assert abs(hor[0, 30, 30] / 2 - 45) <= 1            # au nord : 45°
    assert hor[4, 30, 30] == 0                          # au sud : dégagé
    # soleil au nord à 30° : à l'ombre ; à 60° : au soleil ; soleil au sud à 10° : au soleil
    w = soleil.soleil_recu(hor, np.array([0.0, 0.0, 180.0]), np.array([30.0, 60.0, 10.0]), np.array([1.0, 10.0, 100.0]), np.ones((60, 60), bool))
    assert w[30, 30] == 110.0
    svf = soleil.ciel_visible(hor)
    assert svf[30, 30] < svf[50, 30] <= 1.0


def test_regression_hc1():
    rng = np.random.default_rng(0)
    x1, x2 = rng.normal(size=2000), rng.normal(size=2000)
    y = 1 - 3 * x1 + 0.5 * x2 + rng.normal(scale=0.5, size=2000)
    r = soleil.regression(y, {"a": x1, "b": x2})
    assert abs(r["a"]["coef"] + 3) < 0.05 and abs(r["b"]["coef"] - 0.5) < 0.05 and r["r2"] > 0.9


def test_arbres_espaces_et_loin_des_facades(monkeypatch):
    monkeypatch.setattr(soleil, "coeur", lambda: (slice(0, 100), slice(0, 100)))
    rue = np.zeros((100, 100), bool)
    rue[40:60, :] = True                                # une rue de 20 m de large
    heures = np.tile(np.linspace(0, 8, 100), (100, 1))
    pts = soleil.planter(rue, heures, np.zeros_like(rue), n=50)
    assert len(pts) > 5
    for i, j in pts:
        assert 42 <= i <= 57                            # au moins 3 m (centre à centre) du bâti
    d = min(np.hypot(a[0] - b[0], a[1] - b[1]) for k, a in enumerate(pts) for b in pts[k + 1:])
    assert d >= soleil.ESPACEMENT - 1e-9
    assert soleil.couronnes([(50, 50)], rue.shape).sum() == 29   # disque de 3 m de rayon à 1 m
