"""Tests Delta Lake (MERGE idempotent, contraintes, time travel). Lancés en CI avec TESTS_DELTA=1."""
import os

import pytest
from pyspark.sql import functions as F

from synthetique import courses

pytestmark = pytest.mark.skipif(os.environ.get("TESTS_DELTA") != "1", reason="nécessite les jars Delta (CI)")


@pytest.fixture()
def lac(tmp_path, monkeypatch):
    from pricing import lakehouse as L
    for nom in ("BRONZE", "SILVER", "GOLD"):
        monkeypatch.setattr(L, nom, tmp_path / nom.lower())
    return L, tmp_path


def test_chaine_delta(spark, lac):
    L, tmp = lac
    f = tmp / "juillet.parquet"
    courses(3000).to_parquet(f)
    assert L.ingerer_bronze(spark, f, "2026-07", L.BRONZE) == 3000
    assert L.ingerer_bronze(spark, f, "2026-07", L.BRONZE) == 3000              # relance : pas de doublon
    r1 = L.fusionner_silver(spark, "2026-07", b"cle", L.SILVER)
    r2 = L.fusionner_silver(spark, "2026-07", b"cle", L.SILVER)
    assert r1["inserees"] == 2996 and r2["inserees"] == 0                       # MERGE idempotent
    s = spark.read.format("delta").load(str(L.SILVER))
    assert s.count() == 2996
    # contrainte CHECK : une ligne invalide est refusée
    with pytest.raises(Exception):
        s.limit(1).withColumn("base_passenger_fare", F.lit(-1.0)).write.format("delta").mode("append").save(str(L.SILVER))
    v0 = spark.read.format("delta").option("versionAsOf", 0).load(str(L.SILVER)).count()
    assert v0 == 0                                                              # time travel : table créée vide
    tailles = L.ecrire_gold(spark, L.GOLD, k=2)
    assert tailles["prix_zone_heure"] > 0
