# Pipeline de données : l'électricité française, de l'API à l'entrepôt

Un pipeline de **data engineering** complet et industrialisé : extraction quotidienne des données éCO2mix de RTE, chargement idempotent dans un entrepôt, transformations et **tests de qualité dbt**, orchestration **Airflow**, conteneurs **Docker**, et un job **Spark** sur 3,5 millions de lignes de ventes immobilières. Tout tourne automatiquement sur GitHub Actions avec les données réelles.

```
API ODRÉ (RTE) ──► extraction ──► zone d'atterrissage ──► chargement ──► entrepôt ──► dbt (staging → marts + tests)
                    partitionnée par jour   idempotent        DuckDB / BigQuery
                              ▲ orchestration Airflow (quotidienne, rejouable, rattrapage de l'historique)
```

## Ce que montre le projet

| Brique | Outil | Ce qui est démontré |
|---|---|---|
| Extraction | Python, API REST | Partitionnement par jour (`date=AAAA-MM-JJ`), reprise sur erreur, rejouable |
| Chargement | DuckDB | Idempotence : un jour rechargé remplace l'ancien, sans doublon (testé) |
| Transformation | **dbt** | Modèles staging → marts, dimension calendrier, faits horaires et quotidiens |
| Qualité | **tests dbt** | Unicité, non-nullité, intégrité référentielle, plages de valeurs, journées complètes |
| Orchestration | **Airflow** | DAG quotidien extraction → chargement → `dbt build`, reprises, rattrapage |
| Conteneurs | **Docker**, docker compose | Image du pipeline et image Airflow prête à lancer |
| Gros volumes | **Spark** | Agrégation de 3,5 millions de lignes DVF au niveau des ventes, Parquet partitionné |
| Entrepôt cloud | **BigQuery** | Cible `prod` de dbt prête (compte de service) |
| CI | GitHub Actions | Tests, pipeline réel, vérification du DAG et construction des images à chaque modification |

## Résultats sur les données réelles (juin à août 2026)

- **4 416 relevés** extraits sur 92 jours, **19 modèles et tests dbt** au vert.
- Consommation : **33,0 TWh** en juin, **34,4 TWh** en juillet, **32,1 TWh** en août ; pointe estivale à **60,7 GW**.
- Part des renouvelables dans la production : **29 à 31 %** ; intensité carbone moyenne de **14 à 22 g de CO2 par kWh**.
- Erreur moyenne de la prévision de RTE de la veille sur l'été : **2,6 %**.
- Job Spark : **643 927 ventes de logements** en 2024, **147 Md€**, **28 571 communes**, en moins d'une minute sur un serveur de CI standard.

## Structure

```
pipeline/extract.py        extraction API → data/landing/eco2mix/date=…/eco2mix.csv
pipeline/load.py           chargement idempotent → schéma raw de l'entrepôt
dbt/models/staging/        typage et dédoublonnage
dbt/models/marts/          dim_date, fct_consommation_horaire, fct_mix_quotidien
dbt/tests/                 tests de qualité métier
airflow/dags/              DAG energie_quotidien
spark/agregats_dvf.py      job Spark sur les ventes immobilières
Dockerfile, Dockerfile.airflow, docker-compose.yml
```

## Lancer le projet

```bash
pip install -r requirements.txt
python -m pipeline.extract --debut 2026-08-01 --fin 2026-08-31
python -m pipeline.load
cd dbt && dbt build --profiles-dir .          # cible BigQuery : --target prod

# Orchestrateur Airflow en local
docker compose up                              # puis http://localhost:8080

# Job Spark
spark-submit spark/agregats_dvf.py --entree "data/dvf/full-*.csv.gz" --sortie data/dvf_agregats
```

## Tests

`pytest` vérifie le partitionnement par jour, l'idempotence du chargement (un jour rejoué avec une valeur corrigée remplace l'ancienne) et le job Spark (une vente sur plusieurs lots n'est comptée qu'une fois). En plus, les tests dbt contrôlent la qualité des données à chaque exécution.

## Stack

Python · SQL · dbt · DuckDB · BigQuery · Apache Airflow · Apache Spark (PySpark) · Docker · GitHub Actions · pytest

---
© 2025-2026 Linda Ben Rais. Tous droits réservés : consultation libre, aucune réutilisation sans accord écrit (voir [LICENSE](../LICENSE)).
