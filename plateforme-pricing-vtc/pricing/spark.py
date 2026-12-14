"""Session Spark avec Delta Lake : le même moteur que Databricks, en local ou en CI."""
from __future__ import annotations

import os

from pyspark.sql import SparkSession


def session(nom: str = "pricing-vtc", delta: bool = True) -> SparkSession:
    b = (SparkSession.builder.appName(nom)
         .master(os.environ.get("SPARK_MASTER", "local[*]"))
         .config("spark.driver.memory", os.environ.get("SPARK_DRIVER_MEMORY", "6g"))
         .config("spark.sql.shuffle.partitions", os.environ.get("SPARK_PARTITIONS", "16"))
         # les horodatages TLC sont en heure locale de New York, sans fuseau : lire l heure murale telle quelle
         .config("spark.sql.session.timeZone", "UTC")
         .config("spark.ui.enabled", "false"))
    if not delta:
        return b.getOrCreate()
    from delta import configure_spark_with_delta_pip
    b = (b.config("spark.sql.extensions", "io.delta.sql.DeltaSparkSessionExtension")
          .config("spark.sql.catalog.spark_catalog", "org.apache.spark.sql.delta.catalog.DeltaCatalog")
          .config("spark.databricks.delta.retentionDurationCheck.enabled", "true"))
    return configure_spark_with_delta_pip(b).getOrCreate()
