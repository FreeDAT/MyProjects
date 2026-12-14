import pytest
from pyspark.sql import functions as F

from pricing import transformations as T
from synthetique import courses


@pytest.fixture(scope="module")
def silver(spark):
    bronze = spark.createDataFrame(courses())
    s, bilan = T.vers_silver(bronze, b"cle")
    return s.cache(), {r["_regle_violee"]: r["count"] for r in bilan.collect()}


def test_regles_de_qualite(silver):
    s, bilan = silver
    assert bilan["distance_positive"] == 1 and bilan["prix_positif"] == 1 and bilan["duree_plausible"] == 1 and bilan["zones_connues"] == 1
    assert bilan["remuneration_plausible"] == 1
    assert s.count() == bilan[None] == 4000 - 5


def test_identifiant_pseudonymise_unique_et_stable(spark, silver):
    s, _ = silver
    assert s.select("trip_id").distinct().count() == s.count()
    assert all(len(r.trip_id) == 64 for r in s.select("trip_id").limit(5).collect())
    bis, _ = T.vers_silver(spark.createDataFrame(courses()), b"cle")
    assert bis.select("trip_id").exceptAll(s.select("trip_id")).count() == 0          # même clé, mêmes pseudonymes
    autre, _ = T.vers_silver(spark.createDataFrame(courses()), b"autre-cle")
    assert autre.select("trip_id").intersect(s.select("trip_id")).count() == 0


def test_prix_decompose(silver):
    s, _ = silver
    r = s.select(F.max(F.abs(F.col("prix_passager") - F.col("base_passenger_fare") - F.col("frais"))).alias("e")).first().e
    assert r < 1e-9
    assert "cbd_congestion_fee" in s.columns
    assert s.filter(F.col("operateur") == "Uber").count() > s.filter(F.col("operateur") == "Lyft").count()


def test_marts_k_anonymes(silver):
    s, _ = silver
    pz = T.prix_zone_heure(s, k=3)
    assert pz.filter(F.col("courses") < 3).count() == 0 and pz.count() > 0
    assert T.prix_zone_heure(s, k=10_000).count() == 0                   # rien de publié sous le seuil


def test_heures_de_pointe_plus_cheres_au_mile(silver):
    s, _ = silver
    c = {(r.type_jour, r.heure): r.prix_mile_median for r in T.courbe_heure(s).collect()}
    assert c[("semaine", 8)] > c[("semaine", 13)]


def test_operateurs(silver):
    s, _ = silver
    o = {r.operateur: r for r in T.operateurs(s, k=1).collect()}
    assert o["Uber"].part_chauffeur == pytest.approx(0.72, abs=0.01)
