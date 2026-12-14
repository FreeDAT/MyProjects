"""DAG Airflow (compatible Amazon MWAA) : chaîne mensuelle de la plateforme de pricing.

attendre la publication TLC → lakehouse (bronze, MERGE silver, gold, contrôles) → publication S3
chiffrée → redéploiement de l'API. Chaque tâche est rejouable : bronze réécrit sa partition, silver
fusionne, gold est recalculé, la publication vérifie ses empreintes.
"""
from __future__ import annotations

from datetime import datetime, timedelta

from airflow import DAG
from airflow.operators.bash import BashOperator
from airflow.sensors.python import PythonSensor

PROJET = "/opt/airflow/plateforme-pricing-vtc"


def fichier_publie(mois: str) -> bool:
    import requests
    url = f"https://d37ci6vzurychx.cloudfront.net/trip-data/fhvhv_tripdata_{mois}.parquet"
    return requests.head(url, timeout=30).status_code == 200


with DAG(
    dag_id="pricing_vtc_mensuel",
    description="Courses VTC de New York : lakehouse Delta, marts de prix, publication S3, API",
    start_date=datetime(2026, 1, 1),
    schedule="0 7 5 * *",            # le 5 de chaque mois, mois M-2 (délai de publication de la TLC)
    catchup=False,
    max_active_runs=1,
    default_args={"owner": "data-platform", "retries": 2, "retry_delay": timedelta(minutes=15)},
    tags=["pricing", "delta", "rgpd"],
) as dag:
    mois = "{{ macros.ds_format(macros.ds_add(ds, -60), '%Y-%m-%d', '%Y-%m') }}"

    attente = PythonSensor(task_id="attendre_publication_tlc", python_callable=fichier_publie, op_kwargs={"mois": mois},
                           mode="reschedule", poke_interval=6 * 3600, timeout=10 * 24 * 3600)
    lakehouse = BashOperator(task_id="lakehouse", bash_command=f"cd {PROJET} && python -m pricing.lakehouse --mois {mois}",
                             execution_timeout=timedelta(hours=2))
    publication = BashOperator(task_id="publication_s3",
                               bash_command=f"cd {PROJET} && python -m pricing.export --bucket $BUCKET_GOLD --cle-kms $CLE_KMS_DONNEES")
    deploiement = BashOperator(task_id="redeploiement_api",
                               bash_command="kubectl -n pricing-vtc rollout restart deployment/api-prix && "
                                            "kubectl -n pricing-vtc rollout status deployment/api-prix --timeout=300s")

    attente >> lakehouse >> publication >> deploiement
