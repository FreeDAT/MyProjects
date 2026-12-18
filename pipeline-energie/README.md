# Pipeline de données : l'électricité française, de l'API à l'entrepôt

Un pipeline de **data engineering** complet et industrialisé : extraction quotidienne des données éCO2mix de RTE et des températures des 96 départements métropolitains, chargement idempotent dans un entrepôt, transformations et **tests de qualité dbt**, orchestration **Airflow**, conteneurs **Docker**, et un job **Spark** sur 3,5 millions de lignes de ventes immobilières. Au bout de la chaîne, une **analyse de thermosensibilité** sépare l'effet de la météo de celui de la sobriété. Tout tourne automatiquement sur GitHub Actions avec les données réelles.

> **In English.** A complete data engineering pipeline on French electricity: daily extraction from the RTE éCO2mix API and temperatures for 96 departments, idempotent loading into a warehouse, dbt models and data tests, Airflow DAG, Docker images and a Spark job on 3.5 million property sales. The analysis separates weather from energy savings: each degree below 15 °C adds 2,550 MW; winter 2022-2023 consumption was 7.2% lower at equal weather.

**[Tableau de bord](https://freedat.github.io/MyProjects/pipeline-energie/docs/)**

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

## Électricité et température (2018 à août 2026)

La consommation électrique française dépend d'abord de la météo : sans correction, impossible de dire si elle baisse vraiment. Le pipeline croise la consommation quotidienne avec une température nationale pondérée par la population des départements, puis estime un modèle sur 2018-2019 (avant la crise sanitaire et la crise de l'énergie) : socle, chauffage sous un seuil, climatisation au-dessus, jours de la semaine, jours fériés et congés, température lissée pour l'inertie des bâtiments.

- **Seuil de chauffage : 15 °C. Chaque degré de moins ajoute 2 550 MW en moyenne sur la journée, soit 61 GWh par jour.** Le modèle explique 97 % de la variation quotidienne de 2018-2019 (erreur moyenne 2,5 %).
- **Hiver 2022-2023 : -7,2 % de consommation à météo égale** par rapport au comportement de 2018-2019. La baisse dure : -5,1 %, -5,7 % puis -4,0 % les hivers suivants.
- **La sensibilité au froid n'a presque pas changé** (2 300 à 2 600 MW/°C selon les hivers) : la sobriété a abaissé le niveau de consommation, pas supprimé le chauffage électrique.
- **Consommation corrigée du climat** : 468,6 TWh en 2018, 436,1 TWh en 2023, 442,5 TWh en 2025. La consommation brute de 2021 (468,5 TWh) paraît proche de celle d'avant-crise, mais elle tient à un hiver froid : corrigée, elle est de 452,2 TWh.
- **Qualité des données** : le test dbt des journées complètes repère une seule journée incomplète sur 3 165 (1<sup>er</sup> janvier 2026, 47 relevés au lieu de 48) ; il est passé en avertissement pour signaler l'anomalie sans bloquer la chaîne.

## Premiers résultats sur les données réelles (juin à août 2026)

- **4 416 relevés** extraits sur 92 jours, **19 modèles et tests dbt** au vert.
- Consommation : **33,0 TWh** en juin, **34,4 TWh** en juillet, **32,1 TWh** en août ; pointe estivale à **60,7 GW**.
- Part des renouvelables dans la production : **29 à 31 %** ; intensité carbone moyenne de **14 à 22 g de CO2 par kWh**.
- Erreur moyenne de la prévision de RTE de la veille sur l'été : **2,6 %**.
- Job Spark : **643 927 ventes de logements** en 2024, **147 Md€**, **28 571 communes**, en moins d'une minute sur un serveur de CI standard.

## Structure

```
pipeline/extract.py        extraction API → data/landing/eco2mix/date=…/eco2mix.csv
pipeline/load.py           chargement idempotent → schéma raw de l'entrepôt (éCO2mix et températures)
pipeline/thermosensibilite.py  modèle de référence, gradient par hiver, contrefactuel, correction climatique
dbt/seeds/                 population des départements (pondération de la température)
dbt/models/staging/        typage et dédoublonnage
dbt/models/marts/          dim_date, fct_consommation_horaire, fct_mix_quotidien, fct_meteo_quotidienne, fct_consommation_meteo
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
cd .. && python -m pipeline.thermosensibilite  # modèle, correction climatique, tableau de bord

# Orchestrateur Airflow en local
docker compose up                              # puis http://localhost:8080

# Job Spark
spark-submit spark/agregats_dvf.py --entree "data/dvf/full-*.csv.gz" --sortie data/dvf_agregats
```

## Tests

`pytest` vérifie le partitionnement par jour, l'idempotence du chargement (un jour rejoué avec une valeur corrigée remplace l'ancienne), le job Spark (une vente sur plusieurs lots n'est comptée qu'une fois) et l'analyse de thermosensibilité : sur des données synthétiques au gradient, au seuil et à l'effet de sobriété connus, la méthode les retrouve, et la correction climatique neutralise un hiver artificiellement plus froid. En plus, les tests dbt contrôlent la qualité des données à chaque exécution.

Sources : RTE, éCO2mix ; Météo-France, températures quotidiennes départementales (plateforme ODRÉ) ; INSEE, populations légales.

## Stack

Python · SQL · dbt · DuckDB · BigQuery · Apache Airflow · Apache Spark (PySpark) · Docker · GitHub Actions · pytest

---
© 2025-2026 Linda Ben Rais. Tous droits réservés : consultation libre, aucune réutilisation sans accord écrit (voir [LICENSE](../LICENSE)).
