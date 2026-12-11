import sys
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import agregats  # noqa: E402
import analyses  # noqa: E402

ZONES = pd.DataFrame({"id": [1, 132, 161, 162, 236, 61], "cat": ["A", "A", "Z", "Z", "M", "B"]})


def _ecrire(tmp_path, df, nom):
    f = tmp_path / nom
    con = duckdb.connect()
    con.register("df", df)
    con.execute(f"COPY df TO '{f}' (FORMAT PARQUET)")
    return str(f)


def test_agregation_schema_recent(tmp_path):
    debut = pd.Timestamp("2025-03-03 08:00")
    df = pd.DataFrame({
        "tpep_pickup_datetime": [debut, debut, debut, debut + pd.Timedelta(hours=1), pd.Timestamp("2025-02-28 23:00")],
        "tpep_dropoff_datetime": [debut + pd.Timedelta(minutes=12)] * 3 + [debut + pd.Timedelta(hours=1, seconds=20),
                                                                          pd.Timestamp("2025-02-28 23:30")],
        "trip_distance": [2.0, 2.0, 1.0, 0.5, 3.0],
        "PULocationID": [161, 161, 61, 162, 161], "DOLocationID": [162, 236, 61, 161, 162],
        "fare_amount": [10.0, 12.0, 8.0, 5.0, 9.0], "tip_amount": [2.0, 0, 0, 1.0, 0],
        "cbd_congestion_fee": [0.75, 0.75, 0.0, 0.75, 0.75]})
    r = agregats.agreger_fichier(_ecrire(tmp_path, df, "y.parquet"), "2025-03", ZONES)
    q = r["quotidien"]
    assert r["lignes"] == 5 and q["n"].sum() == 4                      # le trajet de février est écarté
    assert q["n_peage"].sum() == 3 and q["peage"].sum() == pytest.approx(2.25)
    zz = q[(q["o"] == "Z") & (q["d"] == "Z")]
    assert zz["n"].sum() == 2 and zz["n_valides"].sum() == 1          # 0,5 mile en 20 s : écarté des vitesses
    assert zz["dist_valides"].sum() == pytest.approx(2.0) and zz["duree_valides"].sum() == pytest.approx(720)
    z = r["zones"].set_index("zone")
    assert z.loc[161, "departs"] == 2 and z.loc[61, "n_intra"] == 1 and z.loc[61, "n_intra_peage"] == 0


def test_agregation_ancien_schema_sans_zones(tmp_path):
    df = pd.DataFrame({"vendor_name": ["VTS", "CMT"], "Trip_Pickup_DateTime": ["2009-01-04 02:52:00", "2009-01-04 03:31:00"],
                       "Trip_Dropoff_DateTime": ["2009-01-04 03:02:00", "2009-01-04 03:38:00"],
                       "Trip_Distance": [2.63, 4.55], "Fare_Amt": [8.9, 12.1], "Tip_Amt": [0.0, 2.0]})
    r = agregats.agreger_fichier(_ecrire(tmp_path, df, "old.parquet"), "2009-01", ZONES)
    q = r["quotidien"]
    assert q["n"].sum() == 2 and set(q["o"]) == {"X"} and q["n_valides"].sum() == 2
    assert r["colonnes"]["pu"] is None and r["colonnes"]["depart"] == "Trip_Pickup_DateTime"


def test_vtc_duree_en_secondes(tmp_path):
    df = pd.DataFrame({"pickup_datetime": [pd.Timestamp("2025-06-01 10:00")], "dropoff_datetime": [pd.Timestamp("2025-06-01 10:30")],
                       "trip_miles": [5.0], "trip_time": [1500], "PULocationID": [161], "DOLocationID": [61],
                       "base_passenger_fare": [20.0], "tips": [3.0], "cbd_congestion_fee": [1.5]})
    q = agregats.agreger_fichier(_ecrire(tmp_path, df, "f.parquet"), "2025-06", ZONES)["quotidien"]
    assert q["duree_valides"].sum() == 1500 and q["peage"].sum() == 1.5   # trip_time prioritaire sur les horodatages


def test_categories_par_les_trajets_internes():
    zones = pytest.importorskip("zones")
    lookup = pd.DataFrame({"LocationID": [161, 236, 61, 132, 230], "Borough": ["Manhattan", "Manhattan", "Brooklyn", "Queens", "Manhattan"],
                           "Zone": ["Midtown Center", "Upper East Side North", "Crown Heights", "JFK Airport", "Times Sq"],
                           "service_zone": ["Yellow Zone"] * 2 + ["Boro Zone", "Airports", "Yellow Zone"]})
    internes = pd.DataFrame({"id": [161, 236, 61, 230], "n_intra": [5000, 4000, 300, 10], "part_peage_intra": [0.99, 0.01, 0.0, 0.0]})
    z = zones.categories(lookup, internes).set_index("id")["cat"]
    assert z[161] == "Z" and z[236] == "M" and z[61] == "B" and z[132] == "A"
    assert z[230] == "Z"                                              # trop peu de trajets : liste de la carte


def _series(effet=-0.10, seed=0):
    rng = np.random.default_rng(seed)
    jours = pd.date_range("2022-01-01", "2026-06-30")
    saison = 1 + 0.2 * np.sin(2 * np.pi * jours.dayofyear / 365.25)
    semaine = np.where(jours.dayofweek >= 5, 0.8, 1.0)
    choc = np.exp(rng.normal(0, 0.05, len(jours)))                   # commun aux deux groupes
    temoin = 10000 * saison * semaine * choc * np.exp(rng.normal(0, 0.02, len(jours)))
    traite = 30000 * (saison ** 1.5) * semaine * choc * np.exp(rng.normal(0, 0.02, len(jours)))
    traite = traite * np.where(jours >= analyses.DEBUT_PEAGE, np.exp(effet), 1.0)
    return pd.Series(traite, jours), pd.Series(temoin, jours)


def test_difference_annuelle_retrouve_l_effet_et_des_placebos_nuls():
    t, c = _series(-0.10)
    e = {r["periode"]: r for r in analyses.effets(analyses.ecarts_annuels(t, c))}
    assert e["2025 (contre 2024)"]["log"] == pytest.approx(-0.10, abs=0.01)
    assert e["2026 (contre 2024)"]["log"] == pytest.approx(-0.10, abs=0.01)
    for p in ("placebo 2023 (contre 2022)", "placebo 2024 (contre 2023)"):
        assert abs(e[p]["log"]) < 3 * e[p]["se"] + 0.005
    assert "avant le péage" not in e


def test_erreur_type_newey_west_plus_large_si_autocorrelation():
    rng = np.random.default_rng(1)
    x = np.zeros(2000)
    for i in range(1, len(x)):
        x[i] = 0.8 * x[i - 1] + rng.normal()
    _, se = analyses.moyenne_hac(x, lags=30)
    assert se > 2 * x.std() / np.sqrt(len(x))


def test_rupture_de_tendance_retire_la_tendance():
    rng = np.random.default_rng(2)
    jours = pd.date_range("2022-01-01", "2026-06-30")
    ans = (jours - pd.Timestamp("2022-01-01")).days / 365.25
    temoin = pd.Series(10000 * np.exp(rng.normal(0, 0.02, len(jours))), jours)
    # la zone perd 5 % par an depuis toujours, et 8 % de plus avec le péage
    traite = pd.Series(30000 * np.exp(-0.05 * ans + rng.normal(0, 0.02, len(jours))), jours) * np.where(jours >= analyses.DEBUT_PEAGE, np.exp(-0.08), 1)
    annuels = analyses.effets(analyses.ecarts_annuels(traite, temoin))
    r = {x["periode"]: x for x in analyses.ruptures(annuels)}
    assert r["rupture 2025"]["log"] == pytest.approx(-0.08, abs=0.01)
    assert r["rupture 2026"]["log"] == pytest.approx(-0.08, abs=0.015)
    assert abs(r["placebo de rupture 2024"]["log"]) < 0.01
