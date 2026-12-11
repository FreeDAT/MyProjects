"""Tests de la projection Lambert-93, de l'appariement vente / DPE et du modèle hédonique."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import valeur_verte as vv  # noqa: E402


def test_lambert93_vieux_port():
    lon, lat = vv.lambert93_vers_wgs84(np.array([892390.0]), np.array([6247035.0]))
    assert lon[0] == pytest.approx(5.3698, abs=1e-3) and lat[0] == pytest.approx(43.2965, abs=1e-3)


def dpe_ligne(x, y, surface, etiquette, date="2023-01-10"):
    lon, lat = vv.lambert93_vers_wgs84(np.array([x]), np.array([y]))
    return {"lon": lon[0], "lat": lat[0], "surface_habitable_logement": surface, "etiquette_dpe": etiquette,
            "date_dpe": pd.Timestamp(date), "numero_dpe": f"{x}-{surface}", "etiquette_ges": "C", "periode_construction": "1948-1974",
            "conso_5_usages_par_m2_ep": 200, "type_energie_principale_chauffage": "Gaz naturel",
            "coordonnee_cartographique_x_ban": x, "coordonnee_cartographique_y_ban": y}


def vente(x, y, surface, date="2023-06-01"):
    lon, lat = vv.lambert93_vers_wgs84(np.array([x]), np.array([y]))
    return {"longitude": lon[0], "latitude": lat[0], "surface_reelle_bati": surface, "date": pd.Timestamp(date)}


def test_appariement():
    dpe = pd.DataFrame([dpe_ligne(892000, 6247000, 60, "C"),
                        dpe_ligne(892500, 6247000, 80, "E"), dpe_ligne(892505, 6247000, 81, "F"),   # deux candidats ambigus
                        dpe_ligne(893000, 6247000, 70, "B", date="2019-01-01")])                       # DPE trop ancien
    ventes = pd.DataFrame([vente(892010, 6247000, 60.5), vente(892500, 6247000, 80), vente(893000, 6247000, 70),
                           vente(894000, 6247000, 60)])                                                  # aucun DPE proche
    m = vv.apparier(ventes, dpe)
    assert len(m) == 1 and m.loc[0, "etiquette_dpe"] == "C"
    m_non_unique = vv.apparier(ventes, dpe, unique=False)
    assert len(m_non_unique) == 2                       # l'ambiguïté est tranchée par la surface la plus proche
    assert m_non_unique.loc[1, "etiquette_dpe"] == "E"


def test_modele_retrouve_un_effet_simule():
    rng = np.random.default_rng(0)
    n = 4000
    eti = rng.choice(list("ABCDEFG"), n)
    effet = pd.Series(eti).map({"A": 0.10, "B": 0.08, "C": 0.04, "D": 0, "E": -0.03, "F": -0.08, "G": -0.15}).to_numpy()
    commune = rng.choice(["13001", "13055", "13201"], n)
    base = pd.Series(commune).map({"13001": 4500, "13055": 3000, "13201": 3800}).to_numpy()
    m = pd.DataFrame({"etiquette_dpe": eti, "code_commune": commune, "type_local": rng.choice(["Appartement", "Maison"], n),
                      "surface_reelle_bati": rng.uniform(20, 150, n), "periode_construction": rng.choice(["avant 1948", "1948-1974"], n),
                      "date": pd.to_datetime("2023-01-01") + pd.to_timedelta(rng.integers(0, 700, n), "D")})
    m["prix_m2"] = base * np.exp(effet + rng.normal(0, 0.1, n))
    res, r2 = vv.modele_hedonique(m)
    assert res.loc["G", "effet_prix"] == pytest.approx(np.exp(-0.15) - 1, abs=0.02)
    assert res.loc["B", "ic_bas"] > 0
    assert r2 > 0.5
