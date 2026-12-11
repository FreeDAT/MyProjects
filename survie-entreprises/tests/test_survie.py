import sys
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import analyses  # noqa: E402
import donnees  # noqa: E402


def _parquet(tmp_path, df, nom):
    f = tmp_path / nom
    con = duckdb.connect()
    con.register("df", df)
    con.execute(f"COPY df TO '{f}' (FORMAT PARQUET)")
    return str(f)


def test_construire_dates_de_cessation_et_departement_du_siege(tmp_path):
    u = pd.DataFrame({
        "siren": ["1", "2", "3", "4", "5"],
        "dateCreationUniteLegale": ["2018-03-01", "2018-06-01", "2019-01-15", "2018-01-01", "1985-01-01"],
        "etatAdministratifUniteLegale": ["C", "A", "C", "C", "C"],
        "dateDebut": ["2019-02-01", "2018-06-01", "2023-06-01", "2017-01-01", "1990-01-01"],   # 4 : cessation avant création
        "categorieJuridiqueUniteLegale": [5710, 1000, 5499, 5710, 1000],
        "activitePrincipaleUniteLegale": ["56.10A", "62.01Z", "47.11B", "56.10A", "01.11Z"],
        "nomenclatureActivitePrincipaleUniteLegale": ["NAFRev2"] * 5,
        "unitePurgeeUniteLegale": [None, None, None, None, "true"]})
    e = pd.DataFrame({"siren": ["1", "1", "2", "3"], "etablissementSiege": [True, False, True, True],
                      "codeCommuneEtablissement": ["13055", "75056", "97411", "2A004"]})
    r = donnees.construire(_parquet(tmp_path, u, "u.parquet"), _parquet(tmp_path, e, "e.parquet"), "2026-12-01")
    s = r["survie"].set_index(["cohorte", "forme"])
    assert r["lignes"] == {"unites": 5, "etablissements": 4}
    sc = s.loc[(2018, "société commerciale")]
    assert sc["creees"] == 1 and sc["cessees_1an"] == 1 and sc["departement"] == "13" and sc["section"] == "I"
    ei = s.loc[(2018, "entrepreneur individuel")]
    assert ei["departement"] == "974" and ei["cessees_10ans"] == 0
    s19 = s.loc[(2019, "société commerciale")]
    assert s19["cessees_3ans"] == 0 and s19["cessees_5ans"] == 1 and s19["departement"] == "2A"
    f = r["flux"]
    assert f["creations"].sum() == 4 and f["cessations"].sum() == 3        # l'unité purgée est écartée


def test_cohortes_entierement_suivies():
    assert analyses.cohortes_completes(pd.Timestamp("2026-12-01"), 3) == 2022
    assert analyses.cohortes_completes(pd.Timestamp("2026-12-31"), 3) == 2023


def test_effet_territoire_neutralise_les_secteurs():
    # deux départements avec la même survie par secteur mais des secteurs différents : écart nul
    lignes = []
    for dep, part_resto in (("13", 0.8), ("75", 0.2)):
        for coh in range(2015, 2023):
            for sec, n, taux_cess in (("I", int(10000 * part_resto), 0.5), ("J", int(10000 * (1 - part_resto)), 0.2)):
                lignes.append({"cohorte": coh, "forme": "société commerciale", "section": sec, "departement": dep,
                               "creees": n, "cessees_1an": 0, "cessees_2ans": 0, "cessees_3ans": int(n * taux_cess),
                               "cessees_5ans": 0, "cessees_10ans": 0})
    s = pd.DataFrame(lignes)
    t = analyses.effet_territoire(s, pd.Timestamp("2026-12-01"), "société commerciale").set_index("departement")
    assert t.loc["13", "survie_observee"] < t.loc["75", "survie_observee"] - 0.1
    assert abs(t.loc["13", "ecart_points"]) < 0.1 and abs(t.loc["75", "ecart_points"]) < 0.1
