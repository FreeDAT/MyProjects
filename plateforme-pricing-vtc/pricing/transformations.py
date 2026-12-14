"""Transformations PySpark pures (DataFrame vers DataFrame), testables sans stockage.

bronze → silver : typage, règles de qualité, prix décomposé, pseudonymisation de l'identifiant.
silver → gold   : marts de prix par zone, heure et type de jour, tension de l'offre, opérateurs,
                  décomposition des frais, avec suppression des cellules de moins de k courses.
"""
from __future__ import annotations

from pyspark.sql import DataFrame, Window
from pyspark.sql import functions as F

from .config import K_ANONYMAT, OPERATEURS
from .rgpd import hmac_spark

FRAIS = ["tolls", "bcf", "sales_tax", "congestion_surcharge", "airport_fee", "cbd_congestion_fee"]
REGLES = {   # règle de qualité : expression Spark qui doit être vraie pour garder la course
    "distance_positive": "trip_miles > 0 AND trip_miles < 150",
    "duree_plausible": "trip_time >= 60 AND trip_time < 6 * 3600",
    "prix_positif": "base_passenger_fare > 0 AND base_passenger_fare < 1000",
    "vitesse_plausible": "trip_miles / (trip_time / 3600.0) < 80",
    "horodatages_ordonnes": "dropoff_datetime > pickup_datetime",
    "zones_connues": "PULocationID BETWEEN 1 AND 263 AND DOLocationID BETWEEN 1 AND 263",
    # ajoutée après le premier passage sur données réelles : la contrainte CHECK de la table silver a bloqué
    # l'écriture de courses où la rémunération du chauffeur était négative ou plus de 5 fois le tarif de base
    "remuneration_plausible": "driver_pay >= 0 AND driver_pay < 5 * base_passenger_fare",
}


def colonnes_frais(df: DataFrame) -> list[str]:
    return [c for c in FRAIS if c in df.columns]


def vers_silver(bronze: DataFrame, cle: bytes) -> tuple[DataFrame, DataFrame]:
    """Retourne (silver, bilan des règles). Une course rejetée l'est pour la première règle violée."""
    df = bronze
    for c in colonnes_frais(df) + ["tips", "driver_pay", "base_passenger_fare", "trip_miles"]:
        df = df.withColumn(c, F.coalesce(F.col(c).cast("double"), F.lit(0.0)))
    df = df.withColumn("trip_time", F.col("trip_time").cast("long"))
    # les fichiers TLC stockent des horodatages sans fuseau (TIMESTAMP_NTZ) : conversion en heure murale (session UTC)
    for c in ("request_datetime", "on_scene_datetime", "pickup_datetime", "dropoff_datetime"):
        if c in df.columns:
            df = df.withColumn(c, F.col(c).cast("timestamp"))
    regle_violee = F.lit(None).cast("string")
    for nom, expr in reversed(list(REGLES.items())):
        regle_violee = F.when(~F.expr(f"coalesce({expr}, false)"), F.lit(nom)).otherwise(regle_violee)
    df = df.withColumn("_regle_violee", regle_violee)
    bilan = df.groupBy("_regle_violee").count()

    frais = colonnes_frais(df)
    total_frais = sum((F.col(c) for c in frais), F.lit(0.0))
    s = (df.filter(F.col("_regle_violee").isNull())
         .withColumn("operateur", F.coalesce(F.element_at(F.create_map(*[x for k, v in OPERATEURS.items() for x in (F.lit(k), F.lit(v))]),
                                                          F.col("hvfhs_license_num")), F.lit("Autre")))
         .withColumn("trip_id", hmac_spark(F.concat_ws("|", F.col("hvfhs_license_num"), F.col("dispatching_base_num"),
                                                       F.date_format("pickup_datetime", "yyyy-MM-dd'T'HH:mm:ss"),
                                                       F.col("PULocationID").cast("string"), F.col("DOLocationID").cast("string"),
                                                       F.col("trip_miles").cast("string"), F.col("trip_time").cast("string")), cle))
         .withColumn("frais", total_frais)
         .withColumn("prix_passager", F.col("base_passenger_fare") + total_frais)
         .withColumn("prix_par_mile", F.col("base_passenger_fare") / F.col("trip_miles"))
         .withColumn("prix_par_minute", F.col("base_passenger_fare") / (F.col("trip_time") / 60.0))
         .withColumn("part_chauffeur", F.col("driver_pay") / F.col("base_passenger_fare"))
         .withColumn("attente_s", F.when(F.col("request_datetime").isNotNull(),
                                         F.col("pickup_datetime").cast("long") - F.col("request_datetime").cast("long")))
         .withColumn("heure", F.hour("pickup_datetime"))
         .withColumn("type_jour", F.when(F.dayofweek("pickup_datetime").isin(1, 7), "week-end").otherwise("semaine"))
         .withColumn("mois", F.date_format("pickup_datetime", "yyyy-MM"))
         .withColumn("partage", F.col("shared_match_flag") == "Y")
         .select("trip_id", "operateur", "pickup_datetime", "mois", "heure", "type_jour",
                 F.col("PULocationID").alias("zone_depart"), F.col("DOLocationID").alias("zone_arrivee"),
                 "trip_miles", "trip_time", "base_passenger_fare", "frais", "prix_passager", "tips", "driver_pay",
                 "prix_par_mile", "prix_par_minute", "part_chauffeur", "attente_s", "partage", *frais))
    return s, bilan


def _suppression(df: DataFrame, k: int) -> DataFrame:
    return df.filter(F.col("courses") >= k)


def prix_zone_heure(silver: DataFrame, k: int = K_ANONYMAT) -> DataFrame:
    """Prix et demande par zone de départ, heure et type de jour (cellules de moins de k courses supprimées)."""
    g = (silver.filter(~F.col("partage"))
         .groupBy("zone_depart", "type_jour", "heure")
         .agg(F.count("*").alias("courses"),
              F.countDistinct("mois").alias("mois"),
              F.percentile_approx("prix_par_mile", 0.5, 200).alias("prix_mile_median"),
              F.percentile_approx("prix_par_mile", 0.9, 200).alias("prix_mile_p90"),
              F.percentile_approx("prix_passager", 0.5, 200).alias("prix_course_median"),
              F.percentile_approx("trip_miles", 0.5, 200).alias("distance_mediane"),
              F.percentile_approx("attente_s", 0.5, 200).alias("attente_mediane_s"),
              F.avg("part_chauffeur").alias("part_chauffeur")))
    g = g.withColumn("courses_par_jour", F.col("courses") / (F.col("mois") * F.when(F.col("type_jour") == "semaine", 21.7).otherwise(8.7)))
    w = Window.partitionBy("zone_depart")
    # indice de tension : prix au mile de l'heure rapporté à la médiane de la zone, demande rapportée à sa moyenne
    g = (g.withColumn("indice_prix", F.col("prix_mile_median") / F.expr("percentile_approx(prix_mile_median, 0.5)").over(w))
          .withColumn("indice_demande", F.col("courses_par_jour") / F.avg("courses_par_jour").over(w)))
    return _suppression(g, k)


def operateurs(silver: DataFrame, k: int = K_ANONYMAT) -> DataFrame:
    g = (silver.groupBy("mois", "operateur")
         .agg(F.count("*").alias("courses"), F.sum("base_passenger_fare").alias("ca_tarif_base"),
              F.sum("driver_pay").alias("remuneration_chauffeurs"), F.sum("tips").alias("pourboires"),
              F.sum("frais").alias("frais_et_taxes"),
              F.percentile_approx("prix_par_mile", 0.5, 200).alias("prix_mile_median"),
              F.percentile_approx("attente_s", 0.5, 200).alias("attente_mediane_s"),
              F.avg(F.col("partage").cast("double")).alias("part_partagees"))
         .withColumn("part_chauffeur", F.col("remuneration_chauffeurs") / F.col("ca_tarif_base")))
    return _suppression(g, k)


def decomposition_prix(silver: DataFrame) -> DataFrame:
    """Ce que paie le passager, poste par poste, en moyenne par course et par mois."""
    frais = [c for c in FRAIS if c in silver.columns]
    return (silver.groupBy("mois")
            .agg(F.count("*").alias("courses"), F.avg("base_passenger_fare").alias("tarif_base"),
                 *[F.avg(c).alias(c) for c in frais], F.avg("tips").alias("pourboire"),
                 F.avg("driver_pay").alias("remuneration_chauffeur")))


def courbe_heure(silver: DataFrame) -> DataFrame:
    return (silver.filter(~F.col("partage")).groupBy("type_jour", "heure")
            .agg(F.count("*").alias("courses"), F.percentile_approx("prix_par_mile", 0.5, 500).alias("prix_mile_median"),
                 F.percentile_approx("attente_s", 0.5, 500).alias("attente_mediane_s")))
