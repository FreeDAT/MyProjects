# Accessibilité en transports en commun à Marseille

Combien de territoire peut-on atteindre en 15, 30 ou 45 minutes en bus, tram et métro depuis un point de Marseille ? Ce projet calcule des **isochrones à partir des horaires réels** du réseau RTM (GTFS), pour comparer l'accessibilité de différents quartiers et évaluer l'effet d'une nouvelle ligne.

![Isochrones](outputs/isochrones.png)

## Résultats clés

Mardi 15 décembre 2026, départ à 8 h, réseau RTM (2 747 arrêts, 267 875 connexions horaires) :

| Départ | 15 min | 30 min | 45 min |
|---|---:|---:|---:|
| Gare Saint-Charles | 15,9 km² | **80,7 km²** | 156,8 km² |
| Vieux-Port | 12,9 km² | 65,3 km² | 144,2 km² |
| Hôpital Nord | 5,6 km² | 30,3 km² | 86,2 km² |
| Luminy | 5,4 km² | **16,7 km²** | 45,7 km² |

- En 30 minutes, on atteint **près de 5 fois plus de territoire** depuis la gare Saint-Charles que depuis le campus de Luminy.
- Depuis l'Hôpital Nord, l'accessibilité en 30 minutes est **2,7 fois plus faible** qu'à la gare : un enjeu pour les patients et le personnel sans voiture.
- Le calcul complet pour 4 origines prend environ 5 secondes.

## Ce que montre le projet

- **Algorithmique de graphes** : implémentation du *Connection Scan Algorithm* (CSA), l'algorithme utilisé par les calculateurs d'itinéraires, sur les horaires d'un jour de semaine.
- **Modélisation multimodale** : marche à pied en accès (800 m), en correspondance (300 m) et en sortie, à 4,5 km/h.
- **Géotraitement en Python pur** : projection locale, index spatial `cKDTree`, grille de 200 m limitée aux zones desservies.
- **Indicateur décisionnel** : surface atteignable (km²) en 15, 30 et 45 minutes, comparable entre origines, heures et scénarios.

## Données

- **GTFS RTM** (Régie des transports métropolitains), publié en open data sur [transport.data.gouv.fr](https://transport.data.gouv.fr). Le script le télécharge automatiquement via l'API.

## Lancer le projet

```bash
pip install -r requirements.txt
python src/isochrones.py                                  # prochain mardi, départ 8 h
python src/isochrones.py --heure 18:00 --date 2026-03-10  # autre horaire
python src/isochrones.py --gtfs data/rtm_gtfs.zip         # GTFS déjà téléchargé
```

Résultats dans `outputs/` : `isochrones.png` (carte des temps de trajet pour 4 origines) et `indicateurs.json` (km² atteignables par seuil).

## Méthode

1. Sélection des services actifs le jour choisi (`calendar.txt` et `calendar_dates.txt`).
2. Construction des connexions élémentaires (arrêt → arrêt suivant d'une même course), triées par heure de départ.
3. Parcours CSA : une connexion est empruntable si l'on est déjà à bord de la course ou si l'on a atteint son arrêt de départ à temps ; les correspondances à pied sont propagées à chaque amélioration.
4. Temps vers chaque point de la grille = meilleur arrêt + marche finale, ou marche directe.
5. Isochrones tracées par interpolation (`tricontour`).

## Tableau de bord interactif

Isochrones interactives : choisissez un point de départ (gare, métro, hôpital, campus) et une heure, et voyez instantanément jusqu'où l'on va en 15 à 60 minutes.

👉 **[Ouvrir le tableau de bord](https://freedat.github.io/MyProjects/accessibilite-transports-marseille/docs/)**

Le fichier `docs/index.html` est une page autonome, sans serveur ni dépendance. Pour la régénérer : `python src/dashboard.py --gtfs data/rtm_gtfs.zip --date 2026-12-15`.

## Notebook d'exploration

[`notebooks/exploration.ipynb`](notebooks/exploration.ipynb) raconte l'analyse pas à pas, avec ses graphiques et ses conclusions : réseau en chiffres, offre de transport heure par heure, isochrones depuis 4 lieux clés, effet de l'heure de départ (8 h, 14 h, 21 h) et carte des inégalités d'accessibilité calculée depuis 300 arrêts. Il est généré depuis `notebooks/exploration.py`, lisible et versionnable.

## Tests

`pytest` vérifie calendrier GTFS (jours de service et exceptions), construction des connexions, temps de trajet du CSA sur un mini-réseau construit à la main, bus manqué, marche à pied. Ils tournent automatiquement sur GitHub à chaque modification (GitHub Actions, `.github/workflows/tests.yml` à la racine du dépôt).

```bash
pytest -q
```

## Pistes d'amélioration

- Pondérer par la population carroyée de l'INSEE (Filosofi 200 m) pour mesurer le nombre d'**habitants** atteignables.
- Comparer un scénario avec une ligne ajoutée (édition du GTFS) pour chiffrer son gain d'accessibilité.
- Remplacer les distances à vol d'oiseau par le réseau piéton OpenStreetMap.

## Stack

Python · pandas · NumPy · SciPy · Matplotlib · GTFS · API open data · pytest · GitHub Actions · HTML/JavaScript

---
© 2025-2026 Linda Ben Rais. Tous droits réservés : consultation libre, aucune réutilisation sans accord écrit (voir [LICENSE](../LICENSE)).
