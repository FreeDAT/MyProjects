# Accidents de la route : pipeline de données, qualité, SQL et machine learning

Pipeline de bout en bout sur les fichiers nationaux des accidents corporels de la circulation (BAAC, ONISR) : **extraction** depuis l'API data.gouv.fr, **chargement** dans une base SQL, **contrôle qualité**, **analyses SQL** et **modèle prédictif** de la gravité des accidents.

![Modèle de gravité](outputs/modele_gravite.png)

## Résultats clés

Accidents corporels de 2024 en France (54 402 accidents, 92 678 véhicules, 125 187 usagers) :

- **36 %** des accidents sont graves (au moins un tué ou un blessé hospitalisé).
- **Hors agglomération**, plus d'un accident sur deux est grave (**51,5 %**), contre **26,9 %** en agglomération.
- Un **piéton** impliqué a **2,6 fois plus de risques** d'être tué ou hospitalisé qu'un automobiliste (33 % contre 12,5 %).
- Entre **3 h et 5 h du matin**, près d'un accident sur deux est grave, alors que les accidents sont les plus nombreux vers 17 h.
- Le modèle atteint une **ROC-AUC de 0,79** et une **PR-AUC de 0,68** (contre 0,36 pour le hasard). Les facteurs les plus prédictifs sont la **vitesse maximale autorisée**, la présence d'un **deux-roues** et le **type de collision**.
- Contrôle qualité : aucune ligne orpheline entre les tables, aucune coordonnée manquante, 6,2 % d'accidents hors métropole (outre-mer), champs piétons peu renseignés (`etatp` vide à 92 %).

## Ce que montre le projet

- **Data engineering** : téléchargement automatique via l'API, gestion des noms de fichiers et encodages qui changent selon les années, chargement dans SQLite avec index.
- **Qualité des données** : rapport automatique (`outputs/rapport_qualite.md`) sur la complétude, les codes « non renseigné », les doublons, l'intégrité entre tables et la géolocalisation.
- **SQL analytique** : CTE, agrégations, jointures multi-tables (dossier `sql/`), résultats exportés en CSV.
- **Machine learning** : classification des accidents graves (au moins un tué ou blessé hospitalisé) par Gradient Boosting, gestion du déséquilibre de classes, ROC-AUC et PR-AUC comparées au hasard, importance des facteurs.

## Données

- **Bases de données annuelles des accidents corporels de la circulation routière**, ministère de l'Intérieur (ONISR), [data.gouv.fr](https://www.data.gouv.fr). Quatre tables par an : caractéristiques, lieux, véhicules, usagers.

## Lancer le projet

```bash
pip install -r requirements.txt
python src/pipeline.py --annees 2024
```

## Analyses SQL

| Requête | Question |
|---|---|
| `01_accidents_par_heure.sql` | À quelle heure les accidents sont-ils les plus nombreux et les plus graves ? |
| `02_gravite_conditions.sql` | La nuit et la sortie d'agglomération augmentent-elles la gravité ? |
| `03_communes_bouches_du_rhone.sql` | Quelles communes des Bouches-du-Rhône concentrent les accidents graves ? |
| `04_usagers_vulnerables.sql` | Piétons, cyclistes, deux-roues motorisés, automobilistes : qui est le plus exposé ? |

![Accidents par heure](outputs/accidents_par_heure.png)

## Modèle

- Cible : accident avec au moins un usager tué ou hospitalisé.
- Variables : luminosité, météo, type de collision, catégorie de route, vitesse maximale autorisée, état de la surface, heure, jour, présence de deux-roues, de poids lourds ou de piétons.
- Modèle : `HistGradientBoostingClassifier` avec variables catégorielles natives et `class_weight="balanced"`.
- Évaluation : ROC-AUC, PR-AUC (comparée à la part d'accidents graves, qui est le score du hasard), rapport de classification.

Le but n'est pas de « prédire » un accident, mais d'**identifier les facteurs associés à la gravité** pour cibler la prévention.

## Tableau de bord interactif

Tableau de bord par département : nombre d'accidents, part d'accidents graves, tués, profil horaire et contextes à risque, comparés à la moyenne nationale.

👉 **[Ouvrir le tableau de bord](https://freedat.github.io/MyProjects/securite-routiere-pipeline/docs/)**

Le fichier `docs/index.html` est une page autonome, sans serveur ni dépendance. Pour la régénérer : `python src/dashboard.py`.

## Notebook d'exploration

[`notebooks/exploration.ipynb`](notebooks/exploration.ipynb) raconte l'analyse pas à pas, avec ses graphiques et ses conclusions : cartes jour × heure du nombre et de la gravité des accidents, saisonnalité, types de routes et vitesse autorisée, carte de France, vulnérabilité par âge et par type d'usager, choix d'un seuil d'alerte pour le modèle. Il est généré depuis `notebooks/exploration.py`, lisible et versionnable.

## Tests

`pytest` vérifie chargement des fichiers BAAC (y compris les changements de noms de colonnes), rapport qualité, exécution de toutes les requêtes SQL, table de modélisation et apprentissage du modèle. Ils tournent automatiquement sur GitHub à chaque modification (GitHub Actions, `.github/workflows/tests.yml` à la racine du dépôt).

```bash
pytest -q
```

## Pistes d'amélioration

- Carte des points noirs (agrégation spatiale des accidents graves).
- Calibration des probabilités et choix d'un seuil selon un objectif de rappel.
- Suivi des tendances annuelles et tableau de bord Power BI branché sur la base SQL.

## Stack

Python · pandas · SQL (SQLite) · scikit-learn · Matplotlib · API data.gouv.fr · pytest · GitHub Actions · HTML/JavaScript

---
© 2025-2026 Linda Ben Rais. Tous droits réservés : consultation libre, aucune réutilisation sans accord écrit (voir [LICENSE](../LICENSE)).
