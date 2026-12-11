"""Job Spark : agrégats des ventes immobilières françaises (DVF) par commune et par année.

Traite les fichiers DVF complets (plusieurs millions de lignes par an) en parallèle et écrit un
Parquet partitionné par année, prêt à être chargé dans l'entrepôt.

Usage :
    spark-submit spark/agregats_dvf.py --entree "data/dvf/full-*.csv.gz" --sortie data/dvf_agregats
"""
from __future__ import annotations

import argparse

from pyspark.sql import SparkSession, Window
from pyspark.sql import functions as F


def construire(spark: SparkSession, entree: str):
    brut = spark.read.csv(entree, header=True, inferSchema=False)
    lignes = brut.select(
        "id_mutation", F.to_date("date_mutation").alias("date"), "nature_mutation",
        F.col("valeur_fonciere").cast("double").alias("valeur"), "code_commune", "nom_commune", "code_departement",
        "type_local", F.col("surface_reelle_bati").cast("double").alias("surface"))

    # Une vente (mutation) répète sa valeur sur chaque lot : on agrège d'abord au niveau de la vente
    ventes = (lignes.groupBy("id_mutation").agg(
        F.first("date").alias("date"), F.first("nature_mutation").alias("nature"), F.first("valeur").alias("valeur"),
        F.first("code_commune").alias("code_commune"), F.first("nom_commune").alias("commune"),
        F.first("code_departement").alias("dep"),
        F.sum(F.when(F.col("type_local") == "Appartement", 1).otherwise(0)).alias("n_appart"),
        F.sum(F.when(F.col("type_local") == "Maison", 1).otherwise(0)).alias("n_maison"),
        F.sum(F.when(F.col("type_local").startswith("Local"), 1).otherwise(0)).alias("n_local"),
        F.sum(F.when(F.col("type_local").isin("Appartement", "Maison"), F.col("surface"))).alias("surface"))
        .where((F.col("nature") == "Vente") & (F.col("n_local") == 0) & (F.col("n_appart") + F.col("n_maison") == 1))
        .where(F.col("surface").between(9, 500) & (F.col("valeur") > 0))
        .withColumn("type", F.when(F.col("n_appart") == 1, "Appartement").otherwise("Maison"))
        .withColumn("prix_m2", F.col("valeur") / F.col("surface"))
        .where(F.col("prix_m2").between(200, 30000))
        .withColumn("annee", F.year("date")))

    agregats = ventes.groupBy("annee", "dep", "code_commune", "commune", "type").agg(
        F.count("*").alias("ventes"), F.sum("valeur").alias("montant"),
        F.percentile_approx("prix_m2", 0.5, 1000).alias("prix_m2_median"))
    # Évolution annuelle du prix médian, par commune et type de bien
    w = Window.partitionBy("code_commune", "type").orderBy("annee")
    return agregats.withColumn("evol_prix", F.col("prix_m2_median") / F.lag("prix_m2_median").over(w) - 1)


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--entree", required=True)
    p.add_argument("--sortie", required=True)
    a = p.parse_args()
    spark = SparkSession.builder.appName("agregats_dvf").getOrCreate()
    resultat = construire(spark, a.entree)
    resultat.write.mode("overwrite").partitionBy("annee").parquet(a.sortie)
    resume = resultat.groupBy("annee").agg(F.sum("ventes").alias("ventes"), F.round(F.sum("montant") / 1e9, 1).alias("montant_mds"),
                                           F.countDistinct("code_commune").alias("communes")).orderBy("annee")
    resume.show()
    spark.stop()


if __name__ == "__main__":
    main()
