"""Tests du banc : ils tournent sur le jeu fictif, sans réseau."""

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

import banc
import comparer
import synthetique


@pytest.fixture(scope="module")
def rapport(tmp_path_factory):
    return banc.lancer(synthetique.fabriquer(Path(tmp_path_factory.mktemp("jeu"))), repetitions=1)


def op(rapport, nom):
    return next(o for o in rapport["operations"] if o["id"] == nom)


def test_toutes_les_operations_tournent(rapport):
    assert [o["id"] for o in rapport["operations"]] == banc.OPERATIONS
    for o in rapport["operations"]:
        assert all(t > 0 for t in o["temps_s"].values())
        assert o["rustgis_stable"]


def test_aucun_ecart_sur_le_jeu_fictif(rapport):
    assert {o["id"]: o["comparaison"]["verdict"] for o in rapport["operations"] if o["comparaison"]["verdict"] == "écart"} == {}


def test_memes_entites_lues(rapport):
    assert rapport["volumes"] == {"batiments": 302, "parcelles": 400, "adresses": 600, "arrondissements": 4}
    assert op(rapport, "lecture")["comparaison"]["verdict"] == "identique"


def test_surface_geodesique_et_plan_equivalent_concordent(rapport):
    # Surface sur l'ellipsoïde (RustGIS) et dans une projection équivalente (GeoPandas).
    assert op(rapport, "surface")["comparaison"]["ecarts_surface"]["max"] < 1e-6


def test_jointure_et_comptage_identiques(rapport):
    assert op(rapport, "jointure")["comparaison"]["meme_parcelle"] == 1.0
    assert op(rapport, "comptage")["comparaison"]["ecart_total"] == 0


def test_tampon_avec_32_segments_identique(rapport):
    c = op(rapport, "tampon")["comparaison"]
    assert c["ecarts_surface"]["p99"] < 1e-5 and c["iou"]["mediane"] > 0.99999


def test_batiment_a_cheval_coupe_en_deux(rapport):
    c = op(rapport, "intersection")["comparaison"]
    assert c["entites_geopandas"] == c["entites_rustgis"] > 302  # au moins les deux bâtiments placés à cheval
    gp, rg = c["surface_totale_m2"]
    assert abs(gp - rg) / gp < 1e-6


def test_ecart_relatif_et_verdict():
    r = comparer._ecart_relatif(pd.Series([100.0, 0.0, 50.0]), pd.Series([101.0, 0.0, 50.0]))
    assert np.allclose(r, [1 / 101, 0, 0])
    assert comparer._verdict(True, comparer.resume_ecarts(np.array([0.0, 1e-6]))) == "identique"
    assert comparer._verdict(True, comparer.resume_ecarts(np.full(100, 2e-3))) == "équivalent"
    assert comparer._verdict(True, comparer.resume_ecarts(np.full(100, 2e-2))) == "écart"
    assert comparer._verdict(False, None) == "écart"


def test_desaccord_de_jointure_detecte():
    gp = pd.DataFrame({"id": ["a", "b", "c"], "parcelle": ["P1", "P2", None]})
    rg = pd.DataFrame({"id": ["a", "b", "c"], "parcelle": ["P1", "P3", None]})
    c = comparer.comparer("jointure", gp, rg)
    assert c["desaccords"] == 1 and c["verdict"] == "écart" and c["exemples_desaccords"] == [["b", "P2", "P3"]]
