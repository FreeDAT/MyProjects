# API de prix immobilier : du modèle à la production (MLOps)

Un modèle de prix au m² n'a de valeur que s'il est **servi, versionné et surveillé**. Ce projet couvre tout le cycle : entraînement suivi dans MLflow, API FastAPI conteneurisée et testée en charge, contrôle qualité des données entrantes, surveillance de la dérive, et surtout une question rarement traitée : **faut-il réentraîner, et à quel rythme ?** J'y réponds en rejouant 36 mois de production réelle.

**[Tableau de bord de suivi du modèle](https://freedat.github.io/MyProjects/api-prix-immobilier-mlops/docs/)**

## Résultats

Entraînement sur les 20 668 ventes de logements de 2024 dans les Bouches-du-Rhône, évaluation sur les **24 537 ventes de 2025**, que le modèle n'a jamais vues (validation temporelle, comme en production) :

| | Erreur absolue moyenne |
|---|---|
| Référence : prix médian 2024 de la commune | 1 026 €/m² |
| **Modèle (gradient boosting)** | **808 €/m² (−21 %)** |

- R² de 0,53 ; la fourchette à 80 % contient 76 % des ventes réelles de 2025.
- **Aucune dérive détectée** sur 2025 : tous les PSI sont inférieurs à 0,01, et l'erreur reste stable de janvier à décembre (entre 758 et 827 €/m²).
- Les chiffres sont recalculés à chaque exécution du CI (`outputs/metriques.json`, `outputs/rapport_derive.json`).

## Faut-il réentraîner ? Rejeu de 36 mois de production

Chaque mois de 2023 à 2025, le modèle en place prédit les ventes du mois. Quatre politiques sont comparées, toutes avec un contrôle **champion / challenger** (un nouveau modèle n'est déployé que s'il bat le modèle en place sur le dernier mois connu) :

| Politique | Erreur moyenne (marché réel) | Entraînements | Erreur après un choc de prix de −10 % | Biais après le choc | Entraînements |
|---|---:|---:|---:|---:|---:|
| Jamais réentraîné | 826 €/m² | 0 | 829 €/m² | 12,0 % | 0 |
| Chaque janvier | 828 €/m² | 2 | 814 €/m² | 8,6 % | 2 |
| Chaque mois | 826 €/m² | 34 | 807 €/m² | 7,7 % | 34 |
| **Sur alerte** | **824 €/m²** | **1** | **805 €/m²** | **7,6 %** | **13** |

- **Sur un marché stable, réentraîner chaque mois ne sert à rien** : 34 entraînements pour aucun gain, et la surveillance n'a déclenché qu'une alerte en 36 mois.
- **Face à une vraie rupture** (prix réels −10 % à partir de juin 2024), la politique sur alerte fait aussi bien que le réentraînement mensuel, avec presque trois fois moins d'entraînements.
- **Avec le vrai rythme de publication des prix** (DVF paraît deux fois par an, soit environ 6 mois de retard), toutes les politiques réagissent plus tard : le réentraînement annuel devient même pire que de ne rien faire après le choc (`outputs/rejeu_delai_6.json`). Le retard des données compte autant que la stratégie.

## Incidents injectés : la surveillance les détecte-t-elle ?

Le flux de 2024 est volontairement corrompu à partir de juin :

| Incident | Contrôle qualité | Surveillance du modèle | Fausses alertes avant |
|---|---|---|---:|
| Baisse des prix de 10 % | – | détecté en juin (biais de +16 %) | 0 |
| 5 % de surfaces saisies en dm² | lot bloqué en juin | – | 0 |
| 10 % de coordonnées inversées | lot bloqué en juin | – | 0 |
| Afflux de maisons (×2) | – | non détecté, et c'est voulu : l'erreur reste stable | 0 |

## Test de charge : un goulot trouvé et corrigé

Le conteneur (2 cœurs, 2 processus) est bombardé de vraies ventes de 2025. Le premier test a révélé un problème classique : chaque prédiction lançait autant de threads de calcul que de cœurs, et les requêtes simultanées se battaient pour le processeur. Correctif : `OMP_NUM_THREADS=1` dans l'image.

| Scénario | Avant | Après |
|---|---:|---:|
| 8 appels simultanés : débit | 34 req/s | **71 req/s** |
| 8 appels simultanés : latence p95 | 594 ms | **222 ms** |
| 32 appels simultanés : débit | 45 req/s | 68 req/s |
| Lots de 100 logements (`/predict/batch`) | 5 100 logements/s | 5 670 logements/s |

La prédiction par lots traite **80 fois plus de logements par seconde** qu'un appel par logement.

## Architecture

```
DVF (data.gouv.fr)
   │
   ▼
training/train.py ──► MLflow (paramètres, métriques, modèle)
   │                      │
   ▼                      ▼
model/ (3 modèles : quantiles 10 %, 50 %, 90 % + métadonnées et profil de référence)
   │
   ├──► app/main.py (FastAPI) ──► Dockerfile ──► conteneur testé en CI
   │
   └──► monitoring/drift.py ──► PSI par variable, erreur mensuelle, alertes
```

| Brique | Rôle |
|---|---|
| `training/train.py` | Nettoyage DVF (ventes d'un seul logement, bornes de surface et de prix), trois modèles `HistGradientBoostingRegressor` en perte quantile, suivi MLflow, export du modèle et du profil des données d'entraînement |
| `app/main.py` | API FastAPI (modèle chargé au démarrage) : `POST /predict`, `POST /predict/batch` (jusqu'à 1 000 logements), `GET /health`, `GET /model-info` ; validation des entrées par Pydantic |
| `Dockerfile` | Image de service légère (sans MLflow ni données), utilisateur non root, healthcheck |
| `monitoring/drift.py` | PSI par variable sur les déciles d'entraînement, erreur mois par mois, alerte au-delà de 0,2 ou si l'erreur dépasse de 15 % celle du test |
| `.github/workflows/api-prix-immobilier-mlops.yml` | Tests, entraînement, contrôle de dérive, construction de l'image, appel réel de l'API dans le conteneur ; relancé chaque mois |

## Choix de méthode

- **Validation temporelle plutôt qu'aléatoire** : on entraîne sur 2024 et on teste sur 2025. Un découpage aléatoire mélangerait les périodes et surestimerait la performance réelle.
- **Fourchette de prix par régression quantile** : l'API renvoie une estimation et un intervalle à 80 %, plus utile qu'une valeur seule pour un acheteur ou un agent.
- **PSI robuste aux valeurs répétées** : la surface de terrain vaut 0 pour tous les appartements. Le profil de référence enregistre donc la part réelle de chaque classe, et non 10 % par décile, ce qui évite de fausses alertes.
- **Commune inconnue signalée** : si la commune n'existait pas dans les données d'entraînement, la réponse l'indique (`commune_connue: false`).

## Utilisation

```bash
pip install -r requirements.txt
python training/train.py --annee-train 2024 --annee-test 2025   # télécharge DVF, entraîne, trace dans mlflow.db
mlflow ui --backend-store-uri sqlite:///mlflow.db                #  compare les expériences
python monitoring/drift.py --annee 2025                           # rapport de dérive
python monitoring/rejeu.py --delai 6                              # rejeu de production avec 6 mois de retard des prix
uvicorn app.main:app --reload                                     # API sur http://localhost:8000/docs
pytest -q                                                         # 22 tests (modèle, dérive, qualité, rejeu, API)
```

Avec Docker :

```bash
docker build -t api-prix-immobilier .
docker run -p 8000:8000 api-prix-immobilier
curl -X POST localhost:8000/predict -H "Content-Type: application/json" \
  -d '{"type_local":"Appartement","code_commune":"13208","surface":65,"pieces":3,"longitude":5.3806,"latitude":43.2540,"terrain":0,"mois":6}'
```

## Limites

- Les DVF ne décrivent ni l'état du bien, ni l'étage, ni l'exposition : une part importante de la variance reste inexpliquée (R² de 0,53).
- La couverture de la fourchette (76 %) est un peu inférieure aux 80 % visés : les quantiles extrêmes sont plus difficiles à estimer.

Données : [Demandes de valeurs foncières géolocalisées](https://www.data.gouv.fr/fr/datasets/demandes-de-valeurs-foncieres-geolocalisees/), Etalab, Licence Ouverte 2.0.

---
© 2025-2026 Linda Ben Rais. Tous droits réservés : consultation libre, aucune réutilisation sans accord écrit (voir [LICENSE](../LICENSE)).
