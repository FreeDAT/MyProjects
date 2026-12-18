# Intégration des données de patrimoine d'un bailleur social : SQL Server, qualification, recette

Un projet d'**intégration de données** comme on le mène chez un éditeur de plateforme data : récupérer l'extraction du logiciel de gestion du client, la contrôler contre un contrat d'interface, la charger dans **SQL Server**, la qualifier par des règles **T-SQL**, la charger par **MERGE idempotent** dans un entrepôt en étoile, recetter le tout automatiquement, puis la restituer dans **Power BI** et un tableau de bord.

Le « client » est ici l'ensemble du parc social des Bouches-du-Rhône : le **RPLS au logement** (SDES), soit **168 800 logements** au 1er janvier 2025, sur quatre millésimes (2022 à 2025).

> **In English.** A data integration project as run by a data platform vendor: the property extract of a social landlord (the public RPLS register, 168,800 homes in the Bouches-du-Rhône, four yearly releases) is checked against an interface contract, bulk-loaded into SQL Server, qualified by 13 T-SQL rules, loaded through an idempotent MERGE into a star schema, covered by automated acceptance tests and exposed to Power BI. 376 homes rated G (banned from new lettings since 2025), 61.7% without a valid energy certificate on 1 January 2025.

**[Tableau de bord](https://freedat.github.io/MyProjects/integration-bailleur-social/docs/)**

```
API DiDo (SDES) ──► extraction par millésime ──► contrat d'interface ──► fichier UTF-16 ──► BULK INSERT
                                                  (colonnes, alias)                         stg.rpls_extraction
      ┌───────────────────────────────────────────────────────────────────────────────────────┘
      ▼
qual.usp_qualifier (13 règles) ──► dw.usp_charger_millesime (MERGE) ──► rapport.v_* ──► Power BI · tableau de bord
  qual.anomalie, qual.v_synthese      dim_commune, dim_financement,          cahier de recette automatique
                                      dim_dpe, fct_logement, journal
```

## Résultats

- **376 logements classés G**, interdits de nouvelle location depuis le 1er janvier 2025 (436 un an plus tôt), **1 867 classés F** (interdits en 2028) et **6 488 classés E** (en 2034).
- **Martigues concentre 114 des 376 logements G** du département (30 %) et 452 des 1 867 F.
- **61,7 % des logements n'ont pas de DPE valide au 1er janvier 2025** : 13,9 % sans étiquette et 47,9 % avec un diagnostic périmé. Les DPE établis avant le 1er juillet 2021 ont cessé d'être valables le 31 décembre 2024 : la part de diagnostics périmés passe de 37 % à 48 % en un an.
- Les **HLM anciens, financés avant 1977, forment la moitié du parc** (83 817 logements) et portent les deux tiers des étiquettes F et G (1 477 sur 2 243).
- **Suivi d'un millésime à l'autre sans identifiant** : 45,8 % des logements de 2024 sont retrouvés en 2025 par une clé adresse, étage et caractéristiques physiques. Les logements identiques d'un même immeuble ne sont volontairement pas appariés. Parmi les 325 logements G retrouvés, 54 affichent une meilleure étiquette un an plus tard.

## Ce que le projet montre

| Étape du projet client | Réalisation | Fichier |
| --- | --- | --- |
| Accompagner l'extraction | Contrat d'interface : colonnes attendues, obligatoires, formats et **alias**. Il a détecté en conditions réelles que le millésime 2025 renomme `DEPCOM_CODE` en `DEPCOM` et `DEPCOM_LIBELLE` en `LIBCOM` | `contrat/contrat_interface.yml`, `pipeline/extraire.py` |
| Charger | Fichier normalisé en UTF-16, **BULK INSERT** dans un staging en texte large : un code plus long que prévu (incident réel en 2025) ne bloque plus le chargement, il est qualifié ensuite | `sql/01_schemas_staging.sql`, `pipeline/charger.py` |
| Qualifier et valider | **13 règles** en T-SQL : une bloquante (commune), douze avertissements (surfaces, pièces, années, étiquettes, géolocalisation). La fonction `qual.fn_statut_dpe` applique le calendrier de validité des DPE | `sql/02_qualification.sql` |
| Paramétrer les données de référence | Communes (MERGE, type 1), financements regroupés en familles par un **référentiel métier**, étiquettes avec leur année d'interdiction de location | `sql/03_entrepot.sql` |
| Alimenter le modèle analytique | Procédure `dw.usp_charger_millesime` : transaction, **MERGE** inséré, mis à jour, supprimé, tracé dans `dw.journal_chargement`. Rejouer un millésime donne 0 insertion, 0 mise à jour, 0 suppression | `sql/03_entrepot.sql` |
| Recette | Contrôles automatiques à chaque exécution : volumes fichier → staging → entrepôt + rejets, idempotence, clés de référence, somme des communes, 7 cas de validité du DPE | `pipeline/recette.py`, [`outputs/recette.md`](outputs/recette.md) |
| Restitution | Vues `rapport.*`, modèle en étoile exporté en Parquet, **mesures DAX** et documentation du modèle Power BI | `sql/04_rapports.sql`, `powerbi/` |

## Qualité des données (millésime 2025)

| Règle | Lignes | Part |
| --- | ---: | ---: |
| A10 DPE périmé à la date du millésime | 80 844 | 47,9 % |
| A08 Étiquette DPE énergie absente | 23 380 | 13,9 % |
| A12 Logement non géolocalisé | 1 879 | 1,1 % |
| A06 Année de construction absente ou hors bornes | 29 | 0,02 % |
| B01 Commune absente ou hors département (bloquante) | 0 | 0 % |

Le détail par millésime est dans [`outputs/qualite.csv`](outputs/qualite.csv).

## Limites

- Le RPLS diffusé ne contient ni l'identité du bailleur, ni les loyers, ni la vacance : le projet porte sur le parc de tout le département, pas sur un bailleur.
- Sans identifiant de logement, le suivi entre millésimes repose sur une clé reconstituée ; il ne couvre pas les logements identiques d'un même immeuble.
- En 2025, 18 183 logements sont déclarés entrés dans le patrimoine l'année précédente, contre 3 000 à 4 600 les années d'avant. L'écart est signalé, sans être interprété : des transferts de patrimoine entre bailleurs peuvent l'expliquer.

## Lancer le projet

Il faut un SQL Server 2022 (le workflow en démarre un en conteneur Docker).

```bash
pip install -r requirements.txt
export MSSQL_PASSWORD=...           # MSSQL_HOST, MSSQL_PORT, MSSQL_USER facultatifs
export MSSQL_CONTAINER=<id>         # ou MSSQL_BULK_DIR : dossier des fichiers vu par le serveur
python -m pipeline.extraire         # extraction et contrôle du contrat d'interface
python -m pipeline.charger          # staging, qualification, entrepôt, rejeu d'idempotence
pytest -q                           # tests unitaires et recette
python -m pipeline.exporter         # tableau de bord, Parquet pour Power BI
```

Tout s'exécute dans GitHub Actions, avec un service SQL Server, à chaque modification.

## Stack

SQL Server 2022 · T-SQL (procédures stockées, MERGE, fonctions, vues, BULK INSERT) · Python (pymssql, pandas) · Docker · Power BI (DAX, Parquet) · GitHub Actions · HTML/JavaScript

## Données

[Données détaillées au logement du RPLS](https://www.data.gouv.fr/datasets/donnees-detaillees-au-logement-du-repertoire-des-logements-locatifs-des-bailleurs-sociaux-rpls), SDES, Licence Ouverte, via l'API DiDo.

---
© 2025-2026 Linda Ben Rais. Tous droits réservés : consultation libre, aucune réutilisation sans accord écrit (voir [LICENSE](../LICENSE)).
