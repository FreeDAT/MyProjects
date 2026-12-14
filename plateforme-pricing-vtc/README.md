# Plateforme de pricing VTC : lakehouse Delta, AWS, Terraform, Kubernetes, RGPD

Une plateforme de données de pricing comme dans une entreprise de mobilité : les courses Uber et Lyft de New York (fichiers officiels de la Taxi & Limousine Commission, des dizaines de millions de courses par trimestre) passent par un **lakehouse Delta Lake en PySpark** (bronze, silver, gold), sont **pseudonymisées** avec une clé gérée par **KMS**, publiées **chiffrées sur S3** derrière des rôles **IAM** au moindre privilège créés par **Terraform**, servies par une **API déployée sur Kubernetes**, et orchestrées par un **DAG Airflow** compatible Amazon MWAA. La gouvernance **Unity Catalog** et le job **Databricks** sont décrits en Terraform.

**[Tableau de bord](https://freedat.github.io/MyProjects/plateforme-pricing-vtc/docs/)**

## Résultats de la dernière exécution (août à octobre 2026)

**La plateforme**

| Étape | Résultat |
|---|---|
| Bronze | 64,2 millions de lignes brutes, une partition Delta par mois |
| Silver | **61,1 millions de courses** après 7 règles de qualité ; 36 doublons exacts écartés avant le `MERGE` |
| Rejeu du dernier mois | **0 insertion** : le `MERGE` sur l'identifiant pseudonymisé est idempotent |
| Contrôles bloquants avant publication | 5 sur 5 : unicité, prix renseignés, k-anonymat, plages de prix, couverture des zones |
| Gold | 12 283 cellules de prix publiées (258 zones × heure × type de jour), toutes d'au moins 10 courses |
| Terraform sur LocalStack | 3 buckets chiffrés par KMS et versionnés, 2 clés KMS à rotation, 2 rôles IAM ; Unity Catalog et job Databricks validés |
| Publication S3 | 5 marts et un manifeste chiffrés `aws:kms`, empreintes SHA-256 conformes au manifeste |
| Kubernetes (kind) | 2 répliques prêtes en Pod Security « restricted », devis servi à travers le Service |
| Durée en CI | environ 5 minutes par mois de données (20 millions de courses) sur un serveur standard à 4 cœurs |

Les règles de qualité ont rejeté environ 1 million de courses par mois hors des 263 zones de la ville (zones « inconnue » et « hors New York »), quelques milliers de distances nulles et de prix négatifs, et environ 600 courses par mois dont la rémunération du chauffeur était négative ou plus de 5 fois le tarif. Cette dernière règle n'existait pas au départ : c'est la **contrainte `CHECK` de la table silver qui a bloqué l'écriture** au premier passage sur les données réelles. La règle a été ajoutée en amont et ces courses apparaissent désormais dans le bilan au lieu de faire échouer la chaîne.

**Le marché**

- **Uber 72,5 %, Lyft 27,5 %** des courses. Les chauffeurs reçoivent **78 % du tarif de base** chez Uber et 76 % chez Lyft (avant pourboires), un niveau élevé qui reflète le salaire minimum des chauffeurs imposé par la ville.
- Une course coûte en moyenne **26,5 $ de tarif de base** en octobre, plus environ 5,4 $ de taxes et frais : taxe de vente, fonds des chauffeurs, surtaxe de congestion, aéroport et **péage urbain de Manhattan (0,49 $ par course en moyenne)**.
- En semaine, le prix médian au mile passe de **5,0 $ à 4 h à 7,7 $ à 17 h** : le tarif de base comprend aussi le temps passé, et les trajets de l'après-midi sont plus lents.
- Départs les plus chers au mile : Midtown, SoHo, Union Square (plus de 11 $) ; les moins chers : City Island, Glen Oaks, Breezy Point (moins de 4,6 $).
- **Pics de tension** : à Times Square le soir en semaine, le prix au mile atteint 1,5 fois sa norme pour une demande 1,2 fois supérieure. Sur l'ensemble des cellules, 10 % de demande en plus va avec 1,6 % de prix au mile en plus : une association, pas l'effet mesuré d'une politique de prix (la congestion fait monter à la fois la demande et le temps de trajet).

## Ce qui tourne réellement, et ce qui est seulement validé

| Brique | Outil | En CI |
|---|---|---|
| Lakehouse | PySpark 3.5 + Delta Lake 3.2 (le moteur de Databricks) | **Exécuté** sur les 3 derniers mois publiés |
| Stockage et chiffrement | S3, KMS, IAM via Terraform | **Appliqué** sur LocalStack, publication vérifiée |
| Unity Catalog, job Databricks | Terraform (provider Databricks) + `masques.sql` | **Validé** (`terraform validate`), pas d'espace de travail Databricks |
| DataSync | Terraform | **Validé**, désactivé par défaut (non émulé par LocalStack community) |
| Conteneurs et Kubernetes | Docker, kustomize, cluster kind | **Déployé**, test de fumée à travers le Service |
| Orchestration | Airflow 2.10 (compatible MWAA) | **DAG validé** |

LocalStack community n'applique pas les politiques de bucket ni IAM : elles sont écrites et validées, et le chiffrement KMS des objets publiés est vérifié objet par objet.

## Architecture

```
TLC (Parquet mensuel) ──► bronze Delta ──MERGE──► silver Delta ──► gold Delta ──► exports Parquet ──► S3 gold (SSE-KMS)
     DataSync (option)     replaceWhere      HMAC + contrôles      marts k-anonymes                      │
                           par mois          contraintes CHECK                                           ▼
                                                                                         API FastAPI sur Kubernetes
Orchestration : Airflow / MWAA (ou CronJob Kubernetes, ou job Databricks)
Infrastructure : Terraform (AWS : S3, KMS, IAM, DataSync ; Databricks : Unity Catalog, job)
```

## Protection des données

Les fichiers TLC n'ont pas de nom de passager, mais l'horodatage exact d'une prise en charge et ses zones de départ et d'arrivée sont des **quasi-identifiants**. En 2014, des données de taxis new-yorkais publiées avec des numéros de licence hachés en MD5 ont été désanonymisées en quelques minutes, parce que l'ensemble des numéros possibles était petit. La plateforme en tire quatre mesures :

1. **Pseudonymisation par HMAC-SHA256** de l'identifiant de course, calculée en fonctions Spark natives (pas d'UDF Python), vérifiée bit à bit contre la bibliothèque standard. Un test montre qu'un SHA-256 simple se renverse par dictionnaire et qu'un HMAC sans la clé, non.
2. **Clé gérée par KMS** (chiffrement d'enveloppe) : seule la version chiffrée de la clé circule ; le pipeline la déchiffre à l'exécution.
3. **Publication k-anonyme** : aucune cellule de moins de 10 courses dans le gold ; l'export vers S3 refuse un fichier qui violerait ce seuil.
4. **Accès et rétention** : bronze et silver réservés aux ingénieurs dans Unity Catalog, horodatage exact masqué pour les autres lecteurs, expiration des fichiers bruts après 400 jours, `VACUUM` Delta à 7 jours.

## Limites

- Le `MERGE` met à jour toutes les lignes d'un mois rejoué ; en production, une condition de mise à jour (ne réécrire que si une colonne change) réduirait le coût.
- LocalStack community n'applique pas les politiques de bucket ni IAM ; le chiffrement des objets est vérifié, pas le refus d'un dépôt non chiffré.
- Le prix au mile inclut la part liée au temps du tarif de base : il mesure ce que paie un passager par mile parcouru, pas un barème.

## Organisation

| Dossier | Contenu |
|---|---|
| `pricing/` | `lakehouse.py` (bronze, MERGE silver, gold, contrôles, OPTIMIZE, VACUUM), `transformations.py` (PySpark pur), `rgpd.py`, `export.py` (S3 + KMS), `analyse.py` |
| `api/` | API FastAPI : devis estimé, zones en tension |
| `terraform/aws` | S3 (versionnage, chiffrement KMS, blocage public, politiques TLS et chiffrement, cycle de vie), KMS avec rotation, rôles IAM, DataSync |
| `terraform/databricks` | Unity Catalog (identifiant de stockage, emplacements externes, catalogue, schémas, droits), job Databricks ; `masques.sql` |
| `k8s/base` | Namespace en Pod Security « restricted », Deployment, Service, HPA, PodDisruptionBudget, CronJob, NetworkPolicy |
| `airflow/dags` | DAG mensuel : capteur de publication TLC, lakehouse, publication S3, redéploiement de l'API |
| `tests/` | Transformations, Delta (MERGE idempotent, contraintes, time travel), HMAC, attaque par dictionnaire, KMS, export, API |

```bash
pip install -r requirements.txt -r api/requirements.txt
export PSEUDO_CLE=cle-de-developpement
python -m pricing.lakehouse --derniers 1
uvicorn api.main:app
TESTS_DELTA=1 pytest -q
```

---
© 2025-2026 Linda Ben Rais. Tous droits réservés : consultation libre, aucune réutilisation sans accord écrit (voir [LICENSE](../LICENSE)).
