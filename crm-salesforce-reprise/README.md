# Reprise de comptes CRM vers Salesforce : référentiel Sirene, dédoublonnage, Bulk API, SOQL

Le chantier classique d'un projet CRM B2B : remplacer un vieil outil par **Salesforce** sans y importer ses doublons ni ses fiches périmées. Le projet construit un **référentiel de comptes** propre à partir du répertoire Sirene de l'Insee, le modélise en **comptes hiérarchisés** (entreprise → établissements), produit les **métadonnées Salesforce** et les **fichiers Bulk API 2.0**, puis **rapproche et dédoublonne** l'export de l'ancien CRM avant de le reprendre.

Le périmètre : les **12 486 établissements actifs d'au moins 10 salariés des Bouches-du-Rhône**, rattachés à **9 738 entreprises**, extraits des 1,6 million d'établissements du département que compte Sirene.

> **In English.** A B2B CRM migration to Salesforce. A clean account master is built from the French business register (Sirene, 12,486 establishments with 10+ employees in the Bouches-du-Rhône, 9,738 companies), modelled as an account hierarchy, shipped as SFDX metadata (custom fields, record types, validation rules including the SIRET check digit written as a formula, matching and duplicate rules) and Bulk API 2.0 upsert files. A legacy CRM export is then matched and de-duplicated before migration: 99.7% precision and 95.5% recall for automatic matches, against 47.5% recall when relying on the SIRET typed by sales reps.

**[Tableau de bord](https://freedat.github.io/MyProjects/crm-salesforce-reprise/docs/)**

```
Stocks Sirene (Insee, Parquet, 2,8 Go) ──► DuckDB : référentiel 13 ──► modèle Account ──► Account_1_entreprises.csv    (upsert SIREN__c)
                                            cible · fermés · petits      Entreprise /       Account_2_etablissements.csv (upsert SIRET__c,
                                                                         Établissement                                    Parent.SIREN__c)
Export de l'ancien CRM ──► contrôle des SIRET ──► rapprochement en cascade ──► doublons ──► plan de reprise
                           (clé de Luhn)          SIRET · SIREN · flou         compte maître  Account_3_reprise_ancien_crm.csv
                                                                                              recette ──► chargement ──► contrôles SOQL
```

## Résultats

Sur un export d'ancien CRM de **5 486 fiches** (4 900 établissements réels, dont une sur huit saisie deux fois) :

- **Le SIRET saisi par les commerciaux ne suffit pas** : il ne retrouve que **47,5 %** des fiches. 38 % des fiches n'en ont pas, 12 % n'ont que le SIREN, et **146 SIRET ont une clé de contrôle fausse** (faute de frappe repérée par l'algorithme de Luhn).
- **Le rapprochement en cascade retrouve 95,5 % des fiches automatiquement, avec 99,7 % de rapprochements justes**. Avec la file de validation humaine (234 cas), on monte à 97,3 %.
- **10 faux rapprochements automatiques sur 571 fiches introuvables** (1,8 %) : des fiches d'établissements volontairement absents du référentiel, que l'algorithme aurait dû laisser seules.
- **524 paires de doublons détectées, justes à 97,9 %** (87,5 % des doublons réels trouvés).
- **Plan de reprise** : 3 350 fiches reprises sur leur compte Salesforce, 523 fusionnées dans un compte maître, **385 établissements fermés à archiver** plutôt qu'à migrer, 489 hors cible, 221 à valider, 518 à créer sans SIRET.

| Méthode (rapprochements automatiques) | Fiches | Justes |
| --- | ---: | ---: |
| SIRET saisi, valide et présent au référentiel | 2 336 | 100 % |
| SIREN seul, entreprise à un seul établissement | 469 | 99,6 % |
| SIREN seul, établissement départagé par l'adresse | 132 | 99,2 % |
| Rapprochement flou : raison sociale ou enseigne, adresse, bloc géographique | 1 768 | 99,5 % |

## Ce que le projet montre

| Étape d'un projet CRM | Réalisation | Fichier |
| --- | --- | --- |
| Référentiel de comptes | Extraction DuckDB des stocks Sirene (2,8 Go) : établissements actifs de 10 salariés et plus, fermés depuis 2023, échantillon de petits établissements. Entrepreneurs individuels et diffusion partielle exclus (données personnelles) | `pipeline/extraire.py` |
| Modèle de données | Comptes **Entreprise** (SIREN) et **Établissement** (SIRET) hiérarchisés, `Industry` déduit de la NAF par un référentiel, adresse normalisée, coordonnées Lambert 93 converties en GPS | `pipeline/modele.py`, `referentiel/` |
| Paramétrage Salesforce | **Métadonnées SFDX générées** depuis une source unique : 13 champs personnalisés dont 3 clés externes, 2 types d'enregistrement, 5 règles de validation, règle de correspondance et règle de doublons | `salesforce/champs_account.yml`, `salesforce/force-app/` |
| Règle de validation avancée | **Clé de Luhn du SIRET écrite en formule Salesforce**, avec l'exception des établissements de La Poste. Un test vérifie sur 6 000 numéros que la formule donne le même verdict que Python | `salesforce/generer_metadonnees.py`, `tests/test_regles.py` |
| Chargement | Fichiers **Bulk API 2.0 en upsert par clé externe** ; le parent est résolu par `Parent.SIREN__c`, sans Id. Script de chargement : types d'enregistrement de l'org, découpage en lots, échecs récupérés | `outputs/bulk/`, `salesforce/charger_org.py` |
| Qualité et dédoublonnage | Contrôle des identifiants, cascade SIRET → SIREN → flou (rapidfuzz), seuils automatique et file de validation, désignation du compte maître | `pipeline/rapprocher.py` |
| Recette avant chargement | Ce que l'org refuserait est vérifié avant : colonnes inconnues, valeurs hors liste, longueurs, clés externes en double, parent introuvable, SIRET incohérent, plus des seuils de qualité du rapprochement | `tests/test_recette.py` |
| Contrôles après chargement | **Requêtes SOQL** (volumes, secteurs, villes, hiérarchies, établissements fermés avec opportunités ouvertes) et leurs résultats attendus, comparés automatiquement par le script de chargement | `salesforce/soql/`, `outputs/attendus_soql.json` |

## Méthode

1. **Référentiel.** Les stocks Parquet des établissements et des unités légales sont lus par DuckDB, qui ne garde que le département (1 613 066 établissements, tous états confondus). Trois populations : la cible (12 486), les établissements de 10 salariés et plus fermés depuis le 1er janvier 2023 (992), et un échantillon de 3 000 petits établissements actifs.
2. **Ancien CRM.** Aucun export de CRM réel n'est public. On part donc de 4 900 établissements réels et on les dégrade comme une saisie commerciale le fait au fil des années : casse, accents, formes juridiques ajoutées ou retirées, fautes de frappe, voies abrégées, code postal du mauvais arrondissement de Marseille, SIRET absent, tronqué ou mal recopié, fiches saisies deux fois. 500 établissements sont retirés du référentiel : leur bonne réponse est « aucun rapprochement ». La vérité terrain ne sert qu'à l'évaluation.
3. **Rapprochement.** SIRET valide et connu, sinon SIREN (établissement unique, ou départagé par l'adresse), sinon rapprochement flou dans un bloc géographique : le code postal, ou toute la ville de Marseille, où les arrondissements sont souvent mal saisis. Score = 65 % similarité de la raison sociale ou de l'enseigne + 35 % similarité de l'adresse, normalisées, + 3 points si le code postal est identique. Automatique à partir de 88 avec 3 points d'avance sur le deuxième candidat, file de validation entre 75 et 88.
4. **Doublons.** Les fiches rapprochées du même établissement forment un groupe ; la fiche la plus complète devient le compte maître.

## Limites

- **La CI n'a pas d'org Salesforce** : elle génère et contrôle tout ce qu'on déploie et charge, et exécute le plan de chargement, pas le chargement lui-même. Le déploiement se fait avec `sf project deploy start`, le chargement avec `charger_org.py --executer`.
- L'export d'ancien CRM est **simulé à partir d'établissements réels** ; les taux de rapprochement dépendent du type d'erreurs simulées. Un vrai export apporte aussi des contacts, des opportunités et des historiques, absents ici.
- 16 % des établissements ne sont pas géolocalisés par Sirene : ils sont chargés sans coordonnées.
- Le stock Parquet diffusé ne contient pas la catégorie d'entreprise (PME, ETI, GE) : le champ est prévu dans le modèle mais vide.

## Lancer le projet

```bash
pip install -r requirements.txt
# stocks Sirene en Parquet dans data/brut/ (voir .github/workflows/crm-salesforce-reprise.yml)
python -m pipeline.extraire     # référentiel des Bouches-du-Rhône
python -m pipeline.modele       # comptes et fichiers Bulk API 2.0
python -m pipeline.ancien_crm   # export d'ancien CRM et vérité terrain
python -m pipeline.rapprocher   # rapprochement, doublons, plan de reprise, évaluation
python -m pipeline.exporter     # résultats attendus SOQL, tableau de bord
pytest -q                       # tests et recette
python salesforce/generer_metadonnees.py   # régénère force-app/ depuis champs_account.yml
```

Tout s'exécute dans GitHub Actions à chaque modification et au début de chaque mois, à la publication du nouveau stock Sirene.

## Stack

Salesforce (SFDX, champs, types d'enregistrement, règles de validation, de correspondance et de doublons, Bulk API 2.0, SOQL) · Python (DuckDB, pandas, rapidfuzz, pyproj) · qualité et rapprochement de données · pytest · GitHub Actions · HTML/JavaScript

## Données

[Base Sirene des entreprises et de leurs établissements](https://www.data.gouv.fr/datasets/base-sirene-des-entreprises-et-de-leurs-etablissements-siren-siret), Insee, Licence Ouverte 2.0.

---
© 2025-2026 Linda Ben Rais. Tous droits réservés : consultation libre, aucune réutilisation sans accord écrit (voir [LICENSE](../LICENSE)).
