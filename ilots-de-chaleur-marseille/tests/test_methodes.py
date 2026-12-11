import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import inegalites  # noqa: E402


def carreaux_simules(n=3000, seed=0):
    rng = np.random.default_rng(seed)
    x = rng.integers(0, 60, n) * 200 + 3_900_000
    y = rng.integers(0, 60, n) * 200 + 2_230_000
    revenu = rng.lognormal(10, 0.4, n)
    ndvi = np.clip(0.2 + 0.1 * (np.log(revenu) - 10) + rng.normal(0, 0.08, n), 0, 0.9)
    ecart = -6 * ndvi - 0.3 * (np.log(revenu) - 10) + rng.normal(0, 0.5, n)
    ind = rng.integers(20, 800, n).astype(float)
    return pd.DataFrame({"idcar_200m": [f"CRS3035RES200mN{b}E{a}" for a, b in zip(x, y)],
                         "idcar_1km": [f"K{a // 1000}_{b // 1000}" for a, b in zip(x, y)],
                         "lcog_geo": "13201", "ind": ind, "ind_snv": ind * revenu, "men": ind / 2, "men_pauv": ind / 2 * 0.2,
                         "ind_65_79": ind * 0.1, "ind_80p": ind * 0.05, "ind_0_3": ind * 0.04, "log_soc": 10.0, "log_av45": 20.0,
                         "log_45_70": 20.0, "log_70_90": 20.0, "log_ap90": 20.0, "log_inc": 0.0,
                         "x3035": x.astype(float), "y3035": y.astype(float), "ecart_temperature": ecart, "ndvi": ndvi,
                         "ndbi": -ndvi + rng.normal(0, 0.05, n), "altitude": rng.uniform(0, 300, n), "temperature": ecart + 40})


def test_preparer_calcule_les_indicateurs():
    d = inegalites.preparer(carreaux_simules(), np.array([[3_900_000.0, 2_230_000.0]]))
    assert d["part_65p"].iloc[0] == pytest.approx(0.15) and d["part_logement_social"].iloc[0] == pytest.approx(0.125)
    assert (d["distance_eau_km"] >= 0).all()


def test_quantiles_ponderes_par_individus():
    v = pd.Series([1.0, 2.0, 3.0, 4.0])
    w = pd.Series([1, 1, 1, 7])
    q = inegalites.quantiles_ponderes(v, w, 2)
    assert q.tolist() == [1, 1, 1, 2]            # le dernier carreau contient 70 % des habitants


def test_gradient_retrouve_que_les_modestes_ont_plus_chaud():
    d = inegalites.preparer(carreaux_simules(), np.array([[0.0, 0.0]]))
    g = inegalites.gradient(d, bootstrap=30)
    assert g.iloc[0]["ecart_moyen"] > g.iloc[-1]["ecart_moyen"] + 0.5
    assert (g["ic_bas"] <= g["ecart_moyen"]).all() and (g["ecart_moyen"] <= g["ic_haut"]).all()


def test_regression_ponderee_retrouve_les_coefficients():
    rng = np.random.default_rng(1)
    X = np.column_stack([np.ones(5000), rng.normal(size=5000)])
    y = 2 + 0.7 * X[:, 1] + rng.normal(0, 0.1, 5000)
    b, se, _ = inegalites.mcp_cluster(X, y, rng.uniform(1, 5, 5000), rng.integers(0, 300, 5000))
    assert b[1] == pytest.approx(0.7, abs=0.01) and se[1] < 0.01


def test_moran_bruit_et_champ_lisse():
    rng = np.random.default_rng(2)
    xy = rng.uniform(0, 100, (2000, 2))
    assert abs(inegalites.moran(rng.normal(size=2000), xy)) < 0.05
    assert inegalites.moran(np.sin(xy[:, 0] / 15) + np.cos(xy[:, 1] / 15), xy) > 0.8


def test_regressions_et_priorites():
    d = inegalites.preparer(carreaux_simules(), np.array([[3_900_000.0, 2_230_000.0]]))
    r = inegalites.regressions(d)
    seul = r["revenu seul"]["coefficients"]["revenu_z"]["coef"]
    complet = r["+ relief, mer, densité"]["coefficients"]
    assert seul < 0 and abs(complet["revenu_z"]["coef"]) < abs(seul)       # la végétation explique une partie de l'écart
    assert complet["ndvi"]["coef"] == pytest.approx(-6, abs=0.6)
    p = inegalites.priorites(d, complet["ndvi"]["coef"], complet["ndvi"]["se"], {"13201": "Marseille 1er"})
    assert p["carreaux"] > 0 and p["refroidissement_associe_ndvi_plus_0_1"]["degres"] > 0
    assert p["par_commune"][0]["nom_commune"] == "Marseille 1er"


def test_lecture_satellite_et_carreaux():
    pytest.importorskip("rasterio")
    pytest.importorskip("pyproj")
    import carreaux
    import satellite
    assert satellite.temperature_celsius(np.array([44000.0]))[0] == pytest.approx(44000 * 0.00341802 + 149 - 273.15)
    qa = np.array([21824, 22280, 21952], dtype=np.uint16)       # clair, nuage, eau (valeurs Landsat 8 usuelles)
    assert satellite.masque_valide(qa).tolist()[:2] == [True, False]
    x, y = carreaux.coin_sud_ouest(pd.Series(["CRS3035RES200mN2236800E3962400"]))
    assert x[0] == 3962400 and y[0] == 2236800
