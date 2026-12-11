# API de prix immobilier : du modèle à la production (MLOps)

Un modèle de prix au m² n'a de valeur que s'il est **servi, versionné et surveillé**. Ce projet couvre tout le cycle : entraînement suivi dans MLflow, API FastAPI conteneurisée, test de bout en bout du conteneur en CI, et contrôle de la dérive des données chaque mois.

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
| `app/main.py` | API FastAPI (modèle chargé au démarrage) : `POST /predict` (prix au m², fourchette, prix total), `GET /health`, `GET /model-info` ; validation des entrées par Pydantic (commune des Bouches-du-Rhône, bornes de surface et de coordonnées) |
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
uvicorn app.main:app --reload                                     # API sur http://localhost:8000/docs
pytest -q                                                         # 14 tests (modèle, dérive, API)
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
