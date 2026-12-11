# Linda Ben Rais · projets data

[![Tests](https://github.com/FreeDAT/MyProjects/actions/workflows/tests.yml/badge.svg)](https://github.com/FreeDAT/MyProjects/actions/workflows/tests.yml)

**Data Scientist · Data Analyst** : Python, SQL, machine learning et données géospatiales, à Marseille.

J'ai 14 ans d'expérience à transformer des données complexes en décisions, dans la mobilité, la logistique, l'environnement et les services publics. Les projets ci-dessous utilisent uniquement des **données publiques**, car mes travaux professionnels sont couverts par des clauses de confidentialité.

Chaque projet contient un **pipeline reproductible**, un **notebook d'exploration**, un **tableau de bord interactif** en ligne et des **tests automatiques**.

## Projets

### [Accessibilité en transports en commun à Marseille](accessibilite-transports-marseille)
Temps de trajet calculés sur les horaires réels du réseau RTM avec un algorithme de calcul d'itinéraires (*Connection Scan Algorithm*). En 30 minutes, on atteint **près de 5 fois plus de territoire** depuis la gare Saint-Charles que depuis Luminy.
`Graphes` `GTFS` `Géotraitement` `SciPy` · [Tableau de bord](https://freedat.github.io/MyProjects/accessibilite-transports-marseille/docs/) · [Notebook](accessibilite-transports-marseille/notebooks/exploration.ipynb)

### [Prédire le prix au m² des appartements à Marseille](prix-immobilier-marseille-ml)
Modèle de machine learning entraîné sur 8 719 ventes réelles (DVF 2024). La Random Forest réduit l'erreur de **37 %** par rapport au prix médian, et l'analyse des erreurs montre où les données manquent.
`scikit-learn` `Validation croisée` `Ingénierie de variables` `Explicabilité` · [Estimateur en ligne](https://freedat.github.io/MyProjects/prix-immobilier-marseille-ml/docs/) · [Notebook](prix-immobilier-marseille-ml/notebooks/exploration.ipynb)

### [Accidents de la route : pipeline, qualité, SQL et machine learning](securite-routiere-pipeline)
Pipeline de bout en bout sur les 54 402 accidents corporels de 2024 : API open data, base SQL, rapport qualité, requêtes analytiques et modèle de gravité (**ROC-AUC 0,79**).
`ETL` `SQL` `Qualité des données` `Classification` · [Tableau de bord par département](https://freedat.github.io/MyProjects/securite-routiere-pipeline/docs/) · [Notebook](securite-routiere-pipeline/notebooks/exploration.ipynb)

### [Le DPE fait-il le prix ? La valeur verte dans les Bouches-du-Rhône](dpe-valeur-verte)
98 073 ventes reliées aux diagnostics énergétiques de l'ADEME sans identifiant commun, puis modèle hédonique : un logement classé B se vend **7,7 % plus cher** qu'un logement D comparable, mais les passoires ne subissent pas de décote nette dans ce département.
`Appariement de bases` `Économétrie` `Régression hédonique` `Robustesse` · [Simulateur](https://freedat.github.io/MyProjects/dpe-valeur-verte/docs/) · [Notebook](dpe-valeur-verte/notebooks/exploration.ipynb)

### [Pipeline de données : l'électricité française, de l'API à l'entrepôt](pipeline-energie)
Pipeline de data engineering industrialisé : extraction quotidienne des données RTE, chargement idempotent, transformations et **tests de qualité dbt**, orchestration **Airflow**, **Docker**, et un job **Spark** sur 3,5 millions de lignes. Tout s'exécute sur GitHub Actions avec les données réelles.
`dbt` `Airflow` `Spark` `Docker` `DuckDB / BigQuery` `CI`

### [Portrait des territoires français : entrepôt INSEE et BI](territoires-insee-bi)
2,9 millions de valeurs INSEE modélisées **en étoile avec dbt**, testées, exposées à **Power BI** (Parquet, mesures DAX) et à un tableau de bord par département et commune.
`Modélisation dimensionnelle` `dbt` `Power BI / DAX` `Qualité des données` · [Tableau de bord](https://freedat.github.io/MyProjects/territoires-insee-bi/docs/)

### [La végétation de Marseille vue par satellite](vegetation-satellite-marseille)
Images **Sentinel-2** : indice de végétation NDVI à 10 m, composites médians et détection des changements entre 2017 et 2025. L'incendie de juillet 2025 et la repousse après celui de 2016 apparaissent nettement.
`Imagerie satellite` `STAC` `rasterio` `Télédétection` · [Comparateur avant / après](https://freedat.github.io/MyProjects/vegetation-satellite-marseille/docs/)

### [Du modèle à la production : API de prix immobilier (MLOps)](api-prix-immobilier-mlops)
Modèle de prix au m² entraîné sur 2024 et évalué sur les **24 537 ventes de 2025** (validation temporelle), avec une fourchette de prix par régression quantile. Suivi des expériences **MLflow**, API **FastAPI** dans un conteneur **Docker** testé de bout en bout en CI, et **surveillance de la dérive** (PSI) chaque mois. Erreur réduite de **21 %** par rapport au prix médian de la commune.
`MLOps` `FastAPI` `MLflow` `Docker` `Data drift` · [Suivi du modèle](https://freedat.github.io/MyProjects/api-prix-immobilier-mlops/docs/)

### [Déserts médicaux : l'accès aux médecins généralistes en France](acces-medecins-2sfca)
Accessibilité aux 61 213 lieux d'exercice de médecins généralistes pour 34 900 communes, par la méthode **E2SFCA** (celle de l'indicateur APL de la DREES). **4,1 millions d'habitants** vivent en zone très sous-dotée, et 10 577 communes sans médecin sont en réalité bien desservies par leurs voisines.
`Analyse spatiale` `2SFCA` `Arbres k-d` `INSEE` · [Carte interactive](https://freedat.github.io/MyProjects/acces-medecins-2sfca/docs/)

## Stack

Python (pandas, NumPy, SciPy, scikit-learn) · SQL · FastAPI · MLflow · dbt · Airflow · Spark · Docker · DuckDB / BigQuery · PostgreSQL · MongoDB · FME · Power BI · Superset · QGIS / ArcGIS · pytest · GitHub Actions · AWS & Azure

📫 benraislnd@gmail.com
