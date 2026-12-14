"""Couches bronze, silver et gold en Delta Lake, avec les mécanismes d'une plateforme de production.

- bronze : fichiers TLC tels quels, une partition par mois, réécrite à l'identique si on relance
  (`replaceWhere`) ; colonnes d'audit (fichier source, date d'ingestion).
- silver : `MERGE` sur l'identifiant pseudonymisé de la course : rejouer un mois ne crée aucun
  doublon. Contraintes `CHECK` de Delta : une écriture qui les viole échoue au lieu de corrompre la table.
- gold : marts réécrits à chaque exécution, après contrôle de qualité.
- exploitation : historique des versions (time travel), `OPTIMIZE ... ZORDER BY`, `VACUUM` avec la
  rétention par défaut de 7 jours.

Usage : python -m pricing.lakehouse --mois 2026-07 2026-08 2026-09
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import requests
from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F

from . import transformations as T
from .config import BRONZE, BRUTS, GOLD, K_ANONYMAT, ROOT, SILVER, URL_TLC, URL_ZONES
from .rgpd import cle_pseudonymisation

CONTRAINTES = {
    "distance_positive": "trip_miles > 0",
    "prix_positif": "base_passenger_fare > 0",
    "duree_minimale": "trip_time >= 60",
    "part_chauffeur_plausible": "part_chauffeur >= 0 AND part_chauffeur < 5",
}


def telecharger(mois: str, dossier: Path = BRUTS) -> Path:
    dossier.mkdir(parents=True, exist_ok=True)
    cible = dossier / f"fhvhv_tripdata_{mois}.parquet"
    if not cible.exists():
        for essai in range(4):
            try:
                with requests.get(URL_TLC.format(mois=mois), stream=True, timeout=600) as r:
                    r.raise_for_status()
                    with open(cible.with_suffix(".part"), "wb") as f:
                        for bloc in r.iter_content(1 << 22):
                            f.write(bloc)
                cible.with_suffix(".part").rename(cible)
                break
            except requests.RequestException:
                if essai == 3:
                    raise
                time.sleep(15 * (essai + 1))
    return cible


def mois_disponibles(n: int) -> list[str]:
    """Les n derniers mois publiés par la TLC (publication avec environ deux mois de retard)."""
    import datetime as dt
    d, trouves = dt.date.today().replace(day=1), []
    for _ in range(12):
        m = d.strftime("%Y-%m")
        if requests.head(URL_TLC.format(mois=m), timeout=30).status_code == 200:
            trouves.append(m)
            if len(trouves) == n:
                break
        d = (d - dt.timedelta(days=1)).replace(day=1)
    return sorted(trouves)


def ingerer_bronze(spark: SparkSession, fichier: Path, mois: str, chemin: Path = BRONZE) -> int:
    df = (spark.read.parquet(str(fichier))
          .withColumn("_mois", F.lit(mois))
          .withColumn("_fichier_source", F.lit(fichier.name))
          .withColumn("_ingere_le", F.current_timestamp()))
    (df.write.format("delta").mode("overwrite").option("replaceWhere", f"_mois = '{mois}'")
       .option("mergeSchema", "true").partitionBy("_mois").save(str(chemin)))
    return spark.read.format("delta").load(str(chemin)).filter(F.col("_mois") == mois).count()


def creer_silver(spark: SparkSession, chemin: Path = SILVER) -> None:
    from delta.tables import DeltaTable
    if DeltaTable.isDeltaTable(spark, str(chemin)):
        return
    schema = T.vers_silver(spark.read.format("delta").load(str(BRONZE)).limit(0), b"schema")[0].schema
    (DeltaTable.createIfNotExists(spark).location(str(chemin)).addColumns(schema).partitionedBy("mois")
     .property("delta.enableChangeDataFeed", "true").execute())
    for nom, expr in CONTRAINTES.items():
        spark.sql(f"ALTER TABLE delta.`{chemin}` ADD CONSTRAINT {nom} CHECK ({expr})")


def fusionner_silver(spark: SparkSession, mois: str, cle: bytes, chemin: Path = SILVER) -> dict:
    from delta.tables import DeltaTable
    bronze = spark.read.format("delta").load(str(BRONZE)).filter(F.col("_mois") == mois)
    silver, bilan = T.vers_silver(bronze, cle)
    silver = silver.dropDuplicates(["trip_id"])
    creer_silver(spark, chemin)
    cible = DeltaTable.forPath(spark, str(chemin))
    (cible.alias("c").merge(silver.alias("s"), "c.trip_id = s.trip_id AND c.mois = s.mois")
     .whenMatchedUpdateAll().whenNotMatchedInsertAll().execute())
    m = cible.history(1).select("operationMetrics").first()[0]
    regles = {r["_regle_violee"] or "conservees": r["count"] for r in bilan.collect()}
    return {"mois": mois, "regles": regles, "inserees": int(m.get("numTargetRowsInserted", 0)),
            "mises_a_jour": int(m.get("numTargetRowsUpdated", 0))}


def ecrire_gold(spark: SparkSession, chemin: Path = GOLD, k: int = K_ANONYMAT) -> dict[str, int]:
    silver = spark.read.format("delta").load(str(SILVER))
    marts = {"prix_zone_heure": T.prix_zone_heure(silver, k), "operateurs": T.operateurs(silver, k),
             "decomposition_prix": T.decomposition_prix(silver), "courbe_heure": T.courbe_heure(silver)}
    tailles = {}
    for nom, df in marts.items():
        df.write.format("delta").mode("overwrite").option("overwriteSchema", "true").save(str(chemin / nom))
        tailles[nom] = spark.read.format("delta").load(str(chemin / nom)).count()
    return tailles


def controles(spark: SparkSession) -> dict:
    """Contrôles bloquants avant publication : unicité, complétude, plages, k-anonymat des marts."""
    s = spark.read.format("delta").load(str(SILVER))
    n, distincts = s.count(), s.select("trip_id").distinct().count()
    pz = spark.read.format("delta").load(str(GOLD / "prix_zone_heure"))
    resultats = {
        "trip_id_unique": n == distincts,
        "aucun_prix_nul": s.filter(F.col("base_passenger_fare").isNull()).count() == 0,
        "k_anonymat_gold": pz.filter(F.col("courses") < K_ANONYMAT).count() == 0,
        "prix_mile_plausible": pz.filter((F.col("prix_mile_median") < 0.5) | (F.col("prix_mile_median") > 30)).count() == 0,
        "zones_couvertes": pz.select("zone_depart").distinct().count() >= 200,
    }
    return {"lignes_silver": n, "controles": resultats, "tous_valides": all(resultats.values())}


def exploitation(spark: SparkSession) -> dict:
    """Time travel, compactage et nettoyage : ce qu'on fait sur Databricks, ici sur Delta open source."""
    from delta.tables import DeltaTable
    t = DeltaTable.forPath(spark, str(SILVER))
    historique = [r.asDict() for r in t.history().select("version", "operation").orderBy("version").collect()]
    v0 = spark.read.format("delta").option("versionAsOf", 0).load(str(SILVER)).count()
    spark.sql(f"OPTIMIZE delta.`{SILVER}` ZORDER BY (zone_depart, heure)")
    t.vacuum()                                                      # rétention par défaut : 7 jours
    return {"versions": historique, "lignes_version_0": v0}


def zones(spark: SparkSession) -> list[dict]:
    import io

    import pandas as pd
    z = pd.read_csv(io.StringIO(requests.get(URL_ZONES, timeout=60).text))
    return z.rename(columns={"LocationID": "zone", "Borough": "arrondissement", "Zone": "nom"})[["zone", "arrondissement", "nom"]].to_dict(orient="records")


def main() -> None:
    from .spark import session
    p = argparse.ArgumentParser()
    p.add_argument("--mois", nargs="*")
    p.add_argument("--derniers", type=int, default=3)
    a = p.parse_args()
    mois = a.mois or mois_disponibles(a.derniers)
    spark = session()
    cle = cle_pseudonymisation()
    journal = {"mois": mois, "bronze": {}, "silver": []}
    for m in mois:
        t0 = time.time()
        journal["bronze"][m] = ingerer_bronze(spark, telecharger(m), m)
        journal["silver"].append(fusionner_silver(spark, m, cle) | {"secondes": round(time.time() - t0)})
        print(json.dumps(journal["silver"][-1], ensure_ascii=False), flush=True)
    # rejouer le dernier mois : le MERGE ne doit rien insérer
    journal["rejeu"] = fusionner_silver(spark, mois[-1], cle)
    journal["gold"] = ecrire_gold(spark)
    journal["qualite"] = controles(spark)
    journal["exploitation"] = exploitation(spark)
    out = ROOT / "outputs"
    out.mkdir(exist_ok=True)
    (out / "journal_lakehouse.json").write_text(json.dumps(journal, ensure_ascii=False, indent=1, default=str))
    # exports gold en Parquet pour l'API, le tableau de bord et S3
    import pandas as pd
    exp = ROOT / "data" / "exports"
    exp.mkdir(parents=True, exist_ok=True)
    for nom in journal["gold"]:
        spark.read.format("delta").load(str(GOLD / nom)).toPandas().to_parquet(exp / f"{nom}.parquet", index=False)
    pd.DataFrame(zones(spark)).to_parquet(exp / "zones.parquet", index=False)
    print(json.dumps({k: journal[k] for k in ("gold", "qualite", "rejeu")}, ensure_ascii=False, default=str))
    if not journal["qualite"]["tous_valides"]:
        raise SystemExit("Contrôles de qualité en échec : publication bloquée")


if __name__ == "__main__":
    main()
