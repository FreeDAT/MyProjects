"""Tests des calculs (sans réseau)."""

from datetime import date

import geopandas as gpd
import numpy as np
import pandas as pd
from shapely.geometry import Point, box

import calcul


def test_services_actifs_et_exceptions():
    cal = pd.DataFrame({"service_id": ["S", "V"], "tuesday": ["1", "1"], "start_date": ["20260101", "20260701"], "end_date": ["20261231", "20260831"]})
    exc = pd.DataFrame({"service_id": ["S", "X"], "date": ["20260113", "20260113"], "exception_type": ["2", "1"]})
    assert calcul.services_actifs(cal, exc, date(2026, 1, 6)) == {"S"}
    assert calcul.services_actifs(cal, exc, date(2026, 1, 13)) == {"X"}
    assert calcul.services_actifs(cal, None, date(2026, 7, 7)) == {"S", "V"}


def test_mardi_type_evite_un_jour_ferie():
    cal = pd.DataFrame({"service_id": ["S", "T"], "tuesday": ["1", "1"], "start_date": ["20260106", "20260106"], "end_date": ["20260120", "20260120"]})
    exc = pd.DataFrame({"service_id": ["S", "T"], "date": ["20260106", "20260106"], "exception_type": ["2", "2"]})
    j = calcul.mardi_type(cal, exc)
    assert j.weekday() == 1 and j != date(2026, 1, 6)


def test_population_repartie_au_prorata_des_adresses():
    hexa = pd.DataFrame({"code_iris": ["A", "A", "B"], "adresses": [30, 10, 5]})
    iris = pd.DataFrame({"code_iris": ["A", "B"], "population": [2000, 500]})
    assert calcul.repartir_population(hexa, iris).tolist() == [1500.0, 500.0, 500.0]


def test_indicateurs_ponderes():
    pop = pd.Series([100.0, 300.0, 600.0])
    assert calcul.part_desservie(pop, pd.Series([0, 1, 3])) == 0.9
    assert calcul.mediane_ponderee(pd.Series([5, 1, 2]), pop) == 2
    q = calcul.quintiles_de_revenu(pd.Series([10.0, 30.0, np.nan, 20.0, 40.0, 50.0]), pd.Series([1.0] * 6))
    assert q.tolist()[:2] == [1.0, 3.0] and np.isnan(q[2]) and q[5] == 5


def test_json_strict():
    assert calcul.sans_nan({"a": float("nan"), "b": [np.int64(3), np.float32(1.5)]}) == {"a": None, "b": [3, 1.5]}


def test_chaine_rustgis_des_hexagones():
    """Les trois premiers outils de la chaîne, sur des adresses fictives autour du Vieux-Port."""
    import rustgis

    rng = np.random.default_rng(1)
    pts = gpd.GeoDataFrame({"id": range(400)}, geometry=[Point(5.37 + rng.uniform(0, 0.02), 43.29 + rng.uniform(0, 0.02)) for _ in range(400)], crs=4326)
    iris = gpd.GeoDataFrame({"code_iris": ["A", "B"], "nom_iris": ["Ouest", "Est"]}, geometry=[box(5.36, 43.28, 5.38, 43.32), box(5.38, 43.28, 5.40, 43.32)], crs=4326)
    s = rustgis.Session()
    hexa = s.run_tool("a5Aggregate", input=s.add_geopandas(pts, name="adresses"), system="H3", resolution=9)
    centres = s.run_tool("featureToPoint", input=hexa, location="inside")
    joint = s.run_tool("spatialJoin", target=centres, join=s.add_geopandas(iris, name="iris"), match="Within", keepAll="Keep only matching").to_geopandas()
    assert joint["count"].sum() == 400
    assert set(joint["join_code_iris"]) == {"A", "B"}
