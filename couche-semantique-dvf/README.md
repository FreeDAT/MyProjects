# Couche sémantique et agent : interroger les ventes immobilières en français

Les équipes data perdent un temps considérable à répondre aux mêmes questions avec des chiffres qui ne concordent pas, parce que chaque tableau de bord ou chaque requête redéfinit « le prix au m² » à sa façon. Et un agent conversationnel qui écrit son propre SQL invente des colonnes, oublie des filtres de qualité ou répond à des questions que les données ne couvrent pas. Ce projet montre l'architecture inverse : **toutes les ventes de logements de France (DVF)** modélisées avec **dbt** dans **DuckDB**, une **couche sémantique** qui définit une fois pour toutes chaque métrique, et un **agent** qui traduit une question en français en requête de métriques, jamais en SQL libre.

> **In English.** All French home sales (DVF, 15.8 million rows) modelled with dbt in DuckDB, a semantic layer that defines each metric once, and an agent that turns a French question into a metric query, never free SQL: catalogue-only names, bound parameters, small-sample masking, explicit refusals. 41 out of 41 exact queries on in-scope questions and 7 out of 7 correct refusals (a regression benchmark, not a generalisation score).

**[Tableau de bord](https://freedat.github.io/MyProjects/couche-semantique-dvf/docs/)**

## Résultats

Les chiffres sont recalculés à chaque exécution du workflow (voir `outputs/resume.json` et `outputs/evaluation.json`).

| Étape | Volume |
|---|---:|
| Lignes DVF lues (2022 à 2025, France entière) | 15,8 millions |
| Mutations (une par vente) | 5,8 millions |
| Ventes d'un logement unique retenues | 3,06 millions, 32 733 communes |
| Tests de données dbt | 11, tous passés |

| Agent, sur données réelles | Résultat |
|---|---:|
| Requêtes exactement conformes, 41 questions dans le périmètre | 41 sur 41 |
| Questions hors périmètre refusées (loyers, rentabilité, prévision, crédit, bureaux, DPE, salutation) | 7 sur 7 |
| Refus à tort | 0 |

Ce score est une **mesure de non-régression**, pas une mesure de généralisation : le jeu de questions a été écrit en même temps que le planificateur à règles. Il garantit que chaque évolution du catalogue ou du planificateur ne casse rien ; pour mesurer la compréhension de questions inédites, il faudrait un second jeu écrit par d'autres personnes. Le passage aux données réelles a d'ailleurs révélé deux écarts que les données synthétiques ne montraient pas, corrigés dans les modèles dbt : DVF écrit les arrondissements « Paris 15 » ou « Marseille 8Eme », et les noms de communes sans accents ni tirets (« Aix en Provence »).

Quelques réponses de l'agent : prix médian des appartements à Marseille en 2024, **3 061 €/m²** (8 958 ventes) ; à Lyon en 2023, **4 899 €/m²** ; en France, le prix médian au m² des appartements a reculé de 3,0 % en 2024 puis s'est stabilisé en 2025 (+0,6 %), celui des maisons est reparti à la hausse (+2,6 %).

## Comment ça marche

```
Question en français
   │  planificateur (règles déterministes, ou modèle de langage validé)
   ▼
Requête de métriques  {"metriques": ["prix_m2_median"], "filtres": {"ville": "Lyon", "annee": 2024, "type_local": "Appartement"}}
   │  compilateur : noms du catalogue uniquement, paramètres liés, seuil de 10 ventes, variations par fenêtre
   ▼
SQL DuckDB sur fct_ventes_logements (dbt)
   ▼
Réponse : chiffre + nombre de ventes + requête + SQL
```

- **Une seule définition par métrique** (`semantique/metriques.yml`) : prix médian au m², prix médian, nombre de ventes, montant, surface médiane, part des maisons, part du neuf, variations annuelles. Le tableau de bord et l'agent passent par le même compilateur.
- **Garde-fous** : une métrique, une dimension ou une valeur hors catalogue est rejetée ; les valeurs de filtre sont des paramètres liés (pas d'injection) ; une valeur calculée sur moins de 10 ventes est masquée ; les variations annuelles ne comparent que deux années consécutives au même périmètre.
- **Refus explicites** : loyers, rentabilité, DPE, taux de crédit, prévisions, bureaux… l'agent explique pourquoi les données ne permettent pas de répondre au lieu d'inventer.
- **Modèle de langage optionnel** : `PlanificateurModele` accepte n'importe quelle fonction `appel(prompt) -> texte`. Sa sortie JSON passe par le même validateur ; si elle est illisible ou hors catalogue, le planificateur à règles prend le relais.
- **Évaluation** : 48 questions annotées (dont 7 hors périmètre) ; une réponse n'est comptée juste que si la requête est exactement celle attendue.

## Méthode

| Étape | Fichier | Détail |
|---|---|---|
| Données | `src/telecharger.py` | Fichiers annuels DVF géolocalisés (Etalab, DGFiP), France entière, toutes les années publiées |
| Staging | `dbt/models/staging/` | Lignes brutes typées lues directement dans les CSV compressés ; agrégation au niveau de la mutation, car la valeur foncière est répétée sur chaque lot |
| Mart | `dbt/models/marts/fct_ventes_logements.sql` | Ventes d'un seul logement, sans local d'activité, surface de 9 à 1 000 m², prix de 200 à 25 000 €/m² ; arrondissements regroupés en villes ; régions via un seed |
| Tests de données | `dbt/models/marts/schema.yml`, `dbt/tests/` | Unicité de la vente, valeurs permises, intégrité référentielle, bornes de prix |
| Couche sémantique | `semantique/metriques.yml`, `src/semantique.py` | Catalogue et compilateur |
| Agent | `src/agent.py` | Reconnaissance des métriques, dimensions, années, types de logement et lieux (villes, départements, régions, sans accents ni casse ; les noms qui sont aussi des mots courants, comme Cher ou Lot, exigent une majuscule ou un contexte) |
| Évaluation | `evaluation/questions.yml`, `src/evaluer.py` | Exactitude des requêtes, refus corrects, refus à tort |
| Restitution | `src/publier.py`, `docs/index.html` | Galerie des questions avec requête, SQL et résultat ; catalogue ; vues de synthèse |
| Tests | `tests/` | 17 tests : modèles dbt exécutés sur des fichiers DVF synthétiques (bruit compris), compilateur, sécurité, seuil, variations, agent, planificateur à modèle de langage |

```bash
pip install -r requirements.txt
python src/telecharger.py
cd dbt && dbt build --profiles-dir . && cd ..
python src/agent.py "Prix au m² des maisons à Nantes en 2024 ?"
python src/publier.py
pytest -q
```

## Limites

- Le planificateur à règles couvre les formulations du jeu d'évaluation et leurs variantes proches ; une question très libre peut être mal comprise. L'évaluation sur données réelles est publiée telle quelle, échecs compris.
- Les communes homonymes sont départagées par le nombre de ventes (la plus active l'emporte).
- DVF ne couvre pas l'Alsace-Moselle ni Mayotte ; la dernière année publiée est souvent partielle (l'agent prend par défaut la dernière année complète et le dit).
- Les bornes de qualité (surface, prix au m²) sont des variables dbt modifiables en une ligne.

Sources : [Demandes de valeurs foncières géolocalisées, Etalab / DGFiP, data.gouv.fr](https://www.data.gouv.fr/fr/datasets/demandes-de-valeurs-foncieres-geolocalisees/) ; dbt, DuckDB.

---
© 2025-2026 Linda Ben Rais. Tous droits réservés : consultation libre, aucune réutilisation sans accord écrit (voir [LICENSE](../LICENSE)).
