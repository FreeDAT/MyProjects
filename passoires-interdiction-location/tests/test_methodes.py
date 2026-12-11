import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import analyses  # noqa: E402
from appariement import apparier  # noqa: E402
from donnees import lambert93_vers_wgs84, preparer_ventes  # noqa: E402
from econometrie import bunching, discontinuite, regression_fe, saut_densite  # noqa: E402


def test_lambert93_vieux_port():
    lon, lat = lambert93_vers_wgs84(np.array([893200.0]), np.array([6246900.0]))
    assert lon[0] == pytest.approx(5.37, abs=0.02) and lat[0] == pytest.approx(43.29, abs=0.02)


def test_regression_effets_fixes_retrouve_un_effet_connu():
    rng = np.random.default_rng(0)
    n = 20000
    d = pd.DataFrame({"g": rng.integers(0, 400, n), "c": rng.integers(0, 80, n)})
    d["t"] = (rng.random(n) < 0.3).astype(float)
    d["x"] = rng.normal(size=n)
    effet_groupe = rng.normal(0, 2, 400)
    d["y"] = effet_groupe[d["g"]] + 0.5 * d["x"] - 0.1 * d["t"] + rng.normal(0, 0.3, n)
    r = regression_fe(d, "y", ["x", "t"], "g", "c")
    assert r.at["t", "coef"] == pytest.approx(-0.1, abs=0.02)
    assert r.at["x", "coef"] == pytest.approx(0.5, abs=0.02)
    assert 0 < r.at["t", "se"] < 0.02


def test_discontinuite_retrouve_le_saut():
    rng = np.random.default_rng(1)
    x = rng.uniform(320, 520, 30000)
    y = 0.001 * (x - 420) - 0.05 * (x >= 420) + rng.normal(0, 0.1, len(x))
    r = discontinuite(x, y, 420, 60, rng.integers(0, 200, len(x)))
    assert r["saut"] == pytest.approx(-0.05, abs=0.01)


def test_difference_de_discontinuites():
    rng = np.random.default_rng(2)
    x = rng.uniform(320, 520, 40000)
    apres = rng.random(len(x)) < 0.5
    y = -0.02 * (x >= 420) - 0.06 * (x >= 420) * apres + rng.normal(0, 0.1, len(x))
    r = discontinuite(x, y, 420, 80, rng.integers(0, 200, len(x)), periode=apres)
    assert r["diff"] == pytest.approx(-0.06, abs=0.015)


def test_saut_de_densite_nul_sans_tri_et_positif_avec_tri():
    rng = np.random.default_rng(3)
    v = rng.exponential(120, 400000) + 100
    k = np.arange(200, 300)
    n = np.bincount(np.floor(v[(v >= 200) & (v < 300)]).astype(int) - 200, minlength=100).astype(float)
    assert abs(saut_densite(k, n, 250)) < 0.05
    # 30 % des valeurs entre 250 et 262 sont ramenées juste sous 250
    w = v.copy()
    deplace = (w >= 250) & (w < 262) & (rng.random(len(w)) < 0.3)
    w[deplace] = rng.uniform(246, 250, deplace.sum())
    n2 = np.bincount(np.floor(w[(w >= 200) & (w < 300)]).astype(int) - 200, minlength=100).astype(float)
    assert saut_densite(k, n2, 250) > 0.3


def test_bunching_bins_fermes_a_gauche():
    # 420,0 est classé G : il doit tomber dans le bin au-dessus du seuil
    r = bunching(np.r_[np.full(10, 420.0), np.linspace(300, 540, 2000)], 420, degre=1)
    assert r["observe"][r["bins"].index(420)] >= 10


def test_plafond_ges_par_intervalle():
    assert analyses.plafond_ges(250) == 50 and analyses.plafond_ges(251) == 70 and analyses.plafond_ges(420) == 100


def test_periodes_du_calendrier():
    d = pd.Series(pd.to_datetime(["2022-08-01", "2023-01-02", "2024-12-31", "2025-01-01"]))
    assert list(analyses.periode(d)) == ["2022", "2023-2024", "2023-2024", "2025+"]


def test_appariement_unique_et_filtres():
    ventes = pd.DataFrame({"longitude": [5.37, 5.37, 5.40], "latitude": [43.29, 43.29, 43.30],
                           "surface_reelle_bati": [50.0, 80.0, 60.0],
                           "date": pd.to_datetime(["2024-03-01", "2024-03-01", "2024-03-01"])})
    dpe = pd.DataFrame({"lon": [5.37001, 5.37001, 5.37002, 5.40], "lat": [43.29, 43.29, 43.29, 43.30],
                        "surface_habitable_logement": [50.5, 79.0, 80.5, 60.0],
                        "date_dpe": pd.to_datetime(["2024-01-01", "2023-12-01", "2024-02-01", "2020-01-01"]),
                        "etiquette_dpe": ["G", "D", "E", "C"], "numero_dpe": ["a", "b", "c", "d"]})
    m = apparier(ventes, dpe)
    assert m["numero_dpe"].tolist() == ["a"]        # 80 m² : deux candidats → écarté ; 60 m² : DPE trop ancien


def test_preparer_ventes_garde_les_ventes_d_un_seul_logement():
    d = pd.DataFrame({"id_mutation": ["1", "2", "2", "3"], "date_mutation": ["2024-01-01"] * 4, "nature_mutation": "Vente",
                      "valeur_fonciere": [200000, 300000, 300000, 100000], "code_commune": "13201",
                      "type_local": ["Appartement", "Appartement", "Appartement", "Maison"],
                      "surface_reelle_bati": [50, 40, 45, 5], "nombre_pieces_principales": 2,
                      "longitude": 5.37, "latitude": 43.29})
    v = preparer_ventes(d)
    assert v["id_mutation"].tolist() == ["1"]


def test_etiquette_attendue_prend_la_plus_mauvaise_des_deux():
    from analyses import etiquette_attendue
    ep = pd.Series([69, 70, 249, 250, 419, 420])
    ges = pd.Series([5, 5, 5, 60, 101, 5])
    assert etiquette_attendue(ep, ges).tolist() == ["A", "B", "D", "E", "G", "G"]


def test_valeurs_d_origine_avec_le_coefficient_2_3():
    from analyses import reconstituer_valeurs_d_origine
    d = pd.DataFrame({"date_dpe": pd.to_datetime(["2024-05-01", "2024-05-01", "2026-03-01"]),
                      "conso_5_usages_par_m2_ep": [380.0, 300.0, 380.0], "conso_5_usages_par_m2_ef": [200.0, 300.0, 200.0],
                      "emission_ges_5_usages_par_m2": [10.0, 60.0, 10.0], "surface_habitable_logement": [60, 60, 60],
                      "etiquette_dpe": ["F", "E", "F"]})
    r = reconstituer_valeurs_d_origine(d)
    # tout électrique en 2024 : 380 / 1,9 × 2,3 = 460 → G le jour du diagnostic
    assert r["conso_5_usages_par_m2_ep"].tolist() == [460.0, 300.0, 380.0]
    assert r["etiquette_dpe"].tolist() == ["G", "E", "F"]
    assert r["etiquette_publiee"].tolist() == ["F", "E", "F"]


def test_dpe_non_recalcule_garde_tel_quel():
    from analyses import reconstituer_valeurs_d_origine
    d = pd.DataFrame({"date_dpe": pd.to_datetime(["2021-09-01"]), "conso_5_usages_par_m2_ep": [460.0],
                      "conso_5_usages_par_m2_ef": [200.0], "emission_ges_5_usages_par_m2": [10.0],
                      "surface_habitable_logement": [60], "etiquette_dpe": ["G"]})
    r = reconstituer_valeurs_d_origine(d)          # rapport 2,3 : déjà calculé avec l'ancien coefficient
    assert r["conso_5_usages_par_m2_ep"].tolist() == [460.0] and r["etiquette_dpe"].tolist() == ["G"]
