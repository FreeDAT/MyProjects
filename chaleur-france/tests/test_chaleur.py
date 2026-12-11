import gzip
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import analyses  # noqa: E402
import donnees  # noqa: E402


def _csv(tmp_path, lignes):
    entete = "NUM_POSTE;NOM_USUEL;LAT;LON;ALTI;AAAAMMJJHH;RR1;QRR1;T;QT;TD;QTD;TN;QTN;TX;QTX;U;QU"
    f = tmp_path / "H_13_2020-2029.csv.gz"
    with gzip.open(f, "wt") as g:
        g.write(entete + "\n")
        for poste, ts, t, u in lignes:
            g.write(f"{poste};MARSEILLE;43.43;5.21;5;{ts:%Y%m%d%H};0.0;1;{'' if t is None else t};1;;;;;;;{'' if u is None else u};1\n")
    return str(f)


def test_resume_heures_jours_et_definitions_de_meteo_france(tmp_path):
    heures = pd.date_range("2025-07-01 00:00", "2025-07-02 23:00", freq="h")
    t = [20 + 16 * np.sin(np.pi * ((h.hour - 6) % 24) / 24) for h in heures]     # max 36 °C vers 18 h
    t[3] = None                                                                     # une heure manquante
    lignes = [("13054001", h, None if v is None else round(v, 1), 40) for h, v in zip(heures, t)]
    lignes.append(("13054001", pd.Timestamp("2025-07-01 12:00"), 99.0, 40))         # valeur aberrante écartée
    r = donnees.resumer(_csv(tmp_path, lignes))
    a = r["annees"].iloc[0]
    assert r["lignes"] == 49 and a["n_t"] == 47 and a["n_t_ete"] == 47
    vals = pd.Series([v for v in t if v is not None])
    assert a["h30"] == (vals.round(1) >= 30).sum() and a["h35"] == (vals.round(1) >= 35).sum()
    j = r["jours"].set_index("jour")
    # TX du 1er juillet : de 6 h le 1er à 6 h le 2 ; TN du 2 juillet : de 18 h le 1er à 18 h le 2
    tx1 = max(v for h, v in zip(heures, t) if v is not None and pd.Timestamp("2025-07-01 06:00") <= h < pd.Timestamp("2025-07-02 06:00"))
    tn2 = min(v for h, v in zip(heures, t) if v is not None and pd.Timestamp("2025-07-01 18:00") <= h < pd.Timestamp("2025-07-02 18:00"))
    assert j.loc[pd.Timestamp("2025-07-01"), "tx"] == pytest.approx(round(tx1, 1))
    assert j.loc[pd.Timestamp("2025-07-02"), "tn"] == pytest.approx(round(tn2, 1))
    assert r["postes"].iloc[0]["nom"] == "MARSEILLE"


def test_temperature_humide_de_stull():
    import duckdb
    tw = duckdb.connect().execute(f"SELECT {donnees.TW} FROM (SELECT 20.0 AS t, 50.0 AS u)").fetchone()[0]
    assert tw == pytest.approx(13.7, abs=0.1)                     # valeur de référence de Stull (2011)


def _annees(n_stations=30, seed=0):
    rng = np.random.default_rng(seed)
    lignes = []
    for s in range(n_stations):
        for a in range(1985, 2027):
            h30 = max(0, rng.normal(80 + 4 * (a - 1991), 20))           # +40 heures par décennie
            lignes.append({"poste": f"P{s}", "annee": a, "n_t": 8760, "n_t_ete": 2928 if (s > 0 or a % 2) else 100,
                           "h30": h30, "h35": h30 / 10, "t_moy": 12 + 0.04 * (a - 1991) + rng.normal(0, 0.3),
                           "n_tu_ete": 2928, "h_tw24": 1.0, "jours30": h30 / 8, "jours_tx": 153, "nuits20": 5.0, "jours_tn": 153})
    postes = pd.DataFrame({"poste": [f"P{s}" for s in range(n_stations)], "departement": ["13"] * (n_stations - 1) + ["971"]})
    return pd.DataFrame(lignes), postes


def test_panel_exclut_outre_mer_et_stations_lacunaires():
    annees, postes = _annees()
    p = analyses.panel(annees, postes)
    assert "P0" not in p and f"P{len(postes) - 1}" not in p and len(p) == len(postes) - 2


def test_tendance_theil_sen_retrouve_la_pente():
    annees, postes = _annees()
    s = analyses.series_nationales(annees, analyses.panel(annees, postes))
    s = s[s["annee"].between(1991, 2025)]
    t = analyses.tendance(s["annee"].to_numpy(float), s["h30"].to_numpy(float))
    assert t["pente_par_decennie"] == pytest.approx(40, abs=4) and t["p_mann_kendall"] < 0.001
    d = analyses.comparaison_decennies(s)
    assert d["h30"]["rapport"] > 1.5
