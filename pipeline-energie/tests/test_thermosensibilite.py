"""La méthode retrouve un gradient, un seuil et un effet de sobriété connus sur des données synthétiques."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pipeline import extract, thermosensibilite as th  # noqa: E402


def jours(gradient=2500.0, seuil=15.0, sobriete=-0.06, seed=0):
    rng = np.random.default_rng(seed)
    j = pd.date_range("2018-01-01", "2024-12-31", freq="D")
    doy = j.dayofyear.to_numpy()
    t = 12.5 - 8 * np.cos(2 * np.pi * (doy - 15) / 365) + rng.normal(0, 2.5, len(j))
    js = j.isodow.to_numpy() if hasattr(j, "isodow") else (j.dayofweek.to_numpy() + 1)
    p = 46000 + gradient * np.maximum(0, seuil - t) - 4000 * (js >= 6) + rng.normal(0, 400, len(j))
    p = np.where(j.year >= 2022, p * (1 + sobriete), p)
    return pd.DataFrame({"jour": j, "tmoy_ponderee": t, "puissance_moyenne_mw": p, "consommation_gwh": p * 24 / 1000,
                         "jour_semaine": js, "pointe_mw": p * 1.15})


def test_gradient_seuil_et_sobriete_retrouves():
    r = th.analyser(jours())
    m = r["modele"]
    assert m["seuil_chauffage"] == pytest.approx(15, abs=1)
    assert m["gradient_chauffage_mw_par_degre"] == pytest.approx(2500, rel=0.08)
    assert m["r2"] > 0.9
    ecarts = {h["hiver"]: h["ecart_reference"] for h in r["hivers"]}
    assert abs(ecarts["2018-2019"]) < 0.01 and ecarts["2022-2023"] == pytest.approx(-0.06, abs=0.015)


def test_correction_climatique_neutralise_la_meteo():
    d = jours(sobriete=0)
    froid = d.copy()
    froid.loc[froid["jour"].dt.year == 2021, "tmoy_ponderee"] -= 2       # hiver plus froid, même comportement
    froid["puissance_moyenne_mw"] += np.where(froid["jour"].dt.year == 2021,
                                              2500 * (np.maximum(0, 15 - froid["tmoy_ponderee"]) - np.maximum(0, 15 - d["tmoy_ponderee"])), 0)
    froid["consommation_gwh"] = froid["puissance_moyenne_mw"] * 24 / 1000
    a = {x["annee"]: x for x in th.analyser(froid)["annees"]}
    brut = a[2021]["conso_twh"] / a[2020]["conso_twh"] - 1
    corrige = a[2021]["conso_corrigee_twh"] / a[2020]["conso_corrigee_twh"] - 1
    assert brut > 0.03 and abs(corrige) < 0.015


def test_jours_feries():
    f = th.jours_feries([2024])
    assert pd.Timestamp("2024-04-01").date() in f and pd.Timestamp("2024-05-09").date() in f   # lundi de Pâques, Ascension


def test_partitions_temperature(tmp_path):
    df = pd.DataFrame({"date_obs": ["2026-01-01", "2026-01-01", "2026-01-02"], "code_insee_departement": ["01", "13", "01"],
                       "tmin": [1, 5, 2], "tmax": [5, 12, 6], "tmoy": [3, 8.5, 4]})
    assert extract.ecrire_partitions_temperature(df, tmp_path) == {"2026-01-01": 2, "2026-01-02": 1}
