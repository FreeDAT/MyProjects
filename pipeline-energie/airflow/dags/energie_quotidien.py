"""DAG Airflow : pipeline quotidien éCO2mix et températures → entrepôt → dbt → thermosensibilité.

Chaque exécution traite le jour logique de l'exécution (``ds``) : extraction de la veille, chargement
idempotent, puis ``dbt build`` (modèles et tests de qualité). Le rattrapage (catchup) permet de
reconstruire l'historique jour par jour, et chaque tâche est rejouable sans doublon.
"""
from __future__ import annotations

from datetime import datetime, timedelta

from airflow import DAG
from airflow.operators.bash import BashOperator

PROJET = "/opt/pipeline"

defaut = {
    "owner": "data",
    "retries": 3,
    "retry_delay": timedelta(minutes=10),
    "retry_exponential_backoff": True,
}

with DAG(
    dag_id="energie_quotidien",
    description="Consommation et mix électrique français (RTE éCO2mix) : extraction, chargement, dbt",
    start_date=datetime(2026, 6, 1),
    schedule="0 7 * * *",          # chaque matin à 7 h, une fois les données de la veille publiées
    catchup=True,
    max_active_runs=3,
    default_args=defaut,
    tags=["energie", "dbt"],
) as dag:
    extraction = BashOperator(
        task_id="extraction",
        bash_command=f"cd {PROJET} && python -m pipeline.extract --debut {{{{ ds }}}} --fin {{{{ ds }}}}",
    )
    chargement = BashOperator(
        task_id="chargement",
        bash_command=f"cd {PROJET} && python -m pipeline.load",
    )
    transformation = BashOperator(
        task_id="dbt_build",
        bash_command=f"cd {PROJET}/dbt && dbt build --profiles-dir . --target dev",
    )

    thermosensibilite = BashOperator(
        task_id="thermosensibilite",
        bash_command=f"cd {PROJET} && python -m pipeline.thermosensibilite",
    )

    extraction >> chargement >> transformation >> thermosensibilite
