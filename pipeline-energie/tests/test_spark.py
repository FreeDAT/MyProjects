"""Test du job Spark sur un petit DVF simulé : une vente sur plusieurs lots n'est comptée qu'une fois."""
import sys
from pathlib import Path

import pandas as pd
import pytest

pyspark = pytest.importorskip("pyspark")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "spark"))
from agregats_dvf import construire  # noqa: E402


def test_agregats(tmp_path):
    from pyspark.sql import SparkSession
    lignes = []
    for i, (annee, typ, valeur, surface) in enumerate([(2024, "Appartement", 200000, 50), (2024, "Appartement", 300000, 60),
                                                       (2025, "Appartement", 330000, 60), (2025, "Maison", 400000, 100)]):
        base = {"id_mutation": f"m{i}", "date_mutation": f"{annee}-05-01", "nature_mutation": "Vente", "valeur_fonciere": valeur,
                "code_commune": "13208", "nom_commune": "Marseille 8e", "code_departement": "13"}
        lignes.append({**base, "type_local": typ, "surface_reelle_bati": surface})
        lignes.append({**base, "type_local": "Dépendance", "surface_reelle_bati": None})   # cave : même valeur répétée
    pd.DataFrame(lignes).to_csv(tmp_path / "dvf.csv", index=False)
    spark = SparkSession.builder.master("local[1]").appName("test").getOrCreate()
    res = construire(spark, str(tmp_path / "dvf.csv")).toPandas().set_index(["annee", "type"])
    spark.stop()
    assert res.loc[(2024, "Appartement"), "ventes"] == 2
    assert res.loc[(2024, "Appartement"), "montant"] == 500000          # et non 1 000 000
    assert res.loc[(2025, "Appartement"), "evol_prix"] == pytest.approx(5500 / 4000 - 1, rel=0.3)
