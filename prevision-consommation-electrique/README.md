# Prévoir la consommation d'électricité en France, heure par heure

Un modèle de machine learning qui prévoit la veille la consommation nationale d'électricité **heure par heure**, évalué comme en production (réentraînement annuel, test sur l'année suivante) et comparé à la **prévision officielle de RTE**. Les erreurs sont traduites en mégawattheures et en euros.

![Prévisions de janvier](outputs/previsions_janvier.png)

## Résultats clés

| Méthode | Erreur moyenne (MAPE, 2021-2026) | Écart annuel | Coût illustratif (100 €/MWh) |
|---|---:|---:|---:|
| Naïve (même heure, 7 jours avant) | 6,6 % | 29 TWh | 2,9 Md€ |
| **Modèle Gradient Boosting** | **2,5 %** | **11 TWh** | **1,1 Md€** |
| RTE, prévision de la veille | 2,3 % | 10 TWh | 1,0 Md€ |

- Le modèle divise l'erreur de la méthode naïve par **2,7**, soit environ **1,9 Md€** d'écarts évités par an à l'échelle nationale, avec l'hypothèse de 100 €/MWh.
- Il fait **jeu égal ou mieux que RTE depuis 2024** (2,2 à 2,4 % contre 2,6 à 2,8 %). Mais il utilise la **température observée**, quand RTE travaille avec une prévision météo : en production, l'écart se resserrerait.
- **Thermosensibilité** : en hiver, chaque degré en moins ajoute environ **2 300 MW** de consommation, l'équivalent de deux réacteurs nucléaires.
- Les erreurs sont **40 % plus fortes les jours fériés**, et maximales à Noël et pendant les périodes atypiques (confinement et gel d'avril 2021).

![Température et erreurs](outputs/temperature_erreurs.png)

## Méthode

- **Données** : 257 000 relevés semi-horaires éCO2mix (RTE), agrégés à l'heure, et 312 000 températures quotidiennes départementales, sur 2018 à 2026.
- **Variables**, toutes disponibles la veille au moment de la prévision : heure, jour, saison (sinus et cosinus), jours fériés (calculés, y compris Pâques, l'Ascension et la Pentecôte), ponts, août, fêtes de fin d'année, température et degrés de chauffage, consommation de 48 heures et 7 jours avant.
- **Modèle** : `HistGradientBoostingRegressor`.
- **Évaluation** : backtest annuel en fenêtre croissante, pour que le modèle ne voie jamais le futur. On compare à une méthode naïve et à RTE.

## Tableau de bord interactif

👉 **[Ouvrir le tableau de bord](https://freedat.github.io/MyProjects/prevision-consommation-electrique/docs/)**

Choisissez n'importe quelle semaine de 2021 à 2026 pour comparer la consommation réelle, la prévision de RTE et celle du modèle, avec l'erreur de la période et l'erreur par année.

## Notebook d'exploration

[`notebooks/exploration.ipynb`](notebooks/exploration.ipynb) : saisonnalité et profils horaires, sensibilité au froid, backtest, analyse des erreurs par type de jour et pires journées, traduction business.

## Lancer le projet

```bash
pip install -r requirements.txt
python src/prevision.py      # télécharge les données ODRÉ, backtest, indicateurs et graphiques
python src/dashboard.py      # tableau de bord docs/index.html
pytest -q
```

## Tests

`pytest` vérifie le calcul de Pâques et des jours fériés, l'absence de fuite de données (seule la consommation passée disponible la veille est utilisée), le backtest sur le passé uniquement et la mesure de thermosensibilité.

## Limites et pistes

- Remplacer la température observée par une **prévision météo** et pondérer la température par la population.
- Ajouter les **vacances scolaires** et les jours de grève.
- Produire des **intervalles de prévision** (régression quantile) pour dimensionner les réserves.

## Stack

Python · pandas · scikit-learn · séries temporelles · backtesting · Matplotlib · API ODRÉ · pytest · HTML/JavaScript

---
© 2025-2026 Linda Ben Rais. Tous droits réservés : consultation libre, aucune réutilisation sans accord écrit (voir [LICENSE](../LICENSE)).
