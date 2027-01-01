"""Tests sans réseau : lecture du fichier des PAV, indicateurs, algorithme glouton."""

import numpy as np
import pandas as pd

import calcul
import donnees


def test_coordonnees_sous_toutes_les_formes():
    assert donnees.coordonnees({"Longitude": "5,37", "Latitude": "43,29"}) == (5.37, 43.29)
    assert donnees.coordonnees({"geo_point_2d": "43.29, 5.37"}) == (5.37, 43.29)
    assert donnees.coordonnees({"geo_point_2d": {"lat": 43.29, "lon": 5.37}}) == (5.37, 43.29)
    assert donnees.coordonnees({"nom": "sans position"}) is None


def test_flux_reconnus():
    assert donnees.flux({"type_dechet": "Colonne à verre enterrée"}) == "verre"
    assert donnees.flux({"flux": "Emballages ménagers recyclables"}) == "emballages et papiers"
    assert donnees.flux({"nature": "Ordures ménagères"}) == "ordures ménagères"
    assert donnees.flux({"type": "Textile"}) == "textiles"
    assert donnees.flux({"nom": "borne"}) == "autre"


def test_population_et_parts():
    iris = pd.Series(["A", "A", "B", None])
    p = calcul.population_par_adresse(iris, pd.Series({"A": 100.0, "B": 30.0}))
    assert p.tolist() == [50.0, 50.0, 30.0, 0.0]
    d = pd.Series([50.0, 400.0, np.nan, 10.0])
    assert calcul.part_a_moins_de(d, pd.Series([1.0, 1.0, 1.0, 1.0]), 300) == 0.5
    assert calcul.mediane_ponderee(pd.Series([10.0, 20.0, np.nan]), pd.Series([1.0, 3.0, 5.0])) == 20.0


def test_glouton():
    couverture = {0: {1, 2}, 1: {2, 3, 4}, 2: {5}}
    poids = {1: 10.0, 2: 1.0, 3: 1.0, 4: 1.0, 5: 20.0}
    assert calcul.glouton(couverture, poids, 2) == [(2, 20.0), (0, 11.0)]
    assert calcul.glouton(couverture, poids, 5) == [(2, 20.0), (0, 11.0), (1, 2.0)]
