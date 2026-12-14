# Le marché immobilier français de 2022 à 2025 : 15,8 millions de lignes, de la hausse des taux à la reprise

Analyse de **toutes les ventes immobilières de France** sur quatre ans (DVF, 15,8 millions de lignes) : ingestion à grande échelle, modèle de données, indicateurs business par département et par commune, et détection automatique des ventes anormales.

![Marché national](outputs/marche_national.png)

## Résultats clés

| | 2022 | 2023 | 2024 | 2025 |
|---|---:|---:|---:|---:|
| Ventes d'un logement | 928 000 | 729 864 | 658 580 | 746 560 |
| Montants échangés | 226 Md€ | 174 Md€ | 152 Md€ | 176 Md€ |
| Prix médian au m², appartements | 3 457 € | 3 429 € | 3 326 € | 3 346 € |
| Prix médian au m², maisons | 2 208 € | 2 188 € | 2 125 € | 2 181 € |

- Avec la remontée des taux, le marché perd **29 % de ses ventes** et **33 % de ses montants** entre 2022 et 2024, puis rebondit en 2025 (**+13 %** de ventes, **+16 %** de montants), en restant **20 % sous 2022**.
- **Les volumes absorbent le choc, pas les prix** : le prix médian des appartements ne recule que de 4 % au plus bas.
- Les prix baissent surtout dans les marchés chers : **Rhône −11 %**, Hauts-de-Seine, Val-de-Marne et Essonne **−10 %**, Nantes −13 %, Bordeaux −12 %. Ils montent dans les **Alpes du Sud** (Hautes-Alpes +13 %) et sur la **Côte d'Azur** (Cannes +9 %, Nice +8 %).
- **Deux tiers** des 212 communes de plus de 500 ventes par an ont vu leur prix médian baisser.
- Un contrôle qualité par Isolation Forest signale **6 609 ventes atypiques** en 2025 (1 %), trois fois plus souvent « trop bon marché » que « trop chères » : ventes entre proches, viagers ou erreurs de saisie, à exclure des indices de prix.

![Carte des communes](outputs/carte_communes.png)

## Passer à l'échelle

| Étape | Volume | Durée |
|---|---:|---:|
| Lecture par blocs de 500 000 lignes | 15,8 millions de lignes | 76 s (≈ 230 000 lignes/s) |
| Agrégation au niveau de la vente | 5,76 millions de ventes | incluse |
| Table d'analyse des ventes de logements | 3,59 millions de lignes | incluse |
| Base SQLite indexée | 1,1 Go | |

DVF répète la valeur foncière sur chaque lot et chaque parcelle d'une même vente : sommer ligne à ligne surestimerait fortement le marché. L'ingestion agrège donc au niveau de la **mutation**, en gérant les ventes coupées entre deux blocs de lecture, sur un simple ordinateur portable à 2 cœurs.

## Tableau de bord interactif

👉 **[Ouvrir le tableau de bord](https://freedat.github.io/MyProjects/marche-immobilier-france/docs/)**

Chiffres clés, ventes trimestrielles et prix par type de bien pour la France ou n'importe quel département, et carte de 3 567 communes (évolution du prix ou prix au m², détail au survol).

## Notebook d'exploration

[`notebooks/exploration.ipynb`](notebooks/exploration.ipynb) : modèle de données, marché national, départements, communes, détection des anomalies et conclusions business.

## Lancer le projet

```bash
pip install -r requirements.txt
python src/ingestion.py          # télécharge les 4 fichiers DVF (≈ 480 Mo) et construit la base
python src/indicateurs.py        # indicateurs, graphiques et anomalies dans outputs/
python src/dashboard.py          # tableau de bord docs/index.html
pytest -q
```

| Fichier | Contenu |
|---|---|
| `outputs/indicateurs.json` | chiffres clés |
| `outputs/marche_national.csv`, `marche_trimestriel.csv` | ventes, montants et prix |
| `outputs/departements.csv` | ventes, montants, prix, évolutions et part de marché par département |
| `outputs/communes.csv` | 3 567 communes d'au moins 30 ventes par an |
| `outputs/anomalies.csv` | les 500 ventes les plus atypiques de la dernière année |

## Tests

`pytest` vérifie qu'une vente sur plusieurs lots n'est comptée qu'une fois, que l'ingestion par petits blocs ne crée aucun doublon, que les locaux d'activité et les échanges sont exclus, les calculs d'indicateurs et la détection d'une vente aberrante.

## Limites

- DVF ne couvre ni l'Alsace, ni la Moselle, ni Mayotte (livre foncier).
- Le prix médian au m² mélange des biens différents d'une année sur l'autre ; un indice à qualité constante (méthode hédonique ou des ventes répétées) affinerait la mesure.

## Pistes d'amélioration

- Rapporter les ventes au parc de logements de l'INSEE pour mesurer la liquidité de chaque marché.
- Croiser avec les taux de crédit immobilier de la Banque de France.
- Prévoir l'activité trimestrielle par département.

## Stack

Python · pandas · SQL (SQLite) · scikit-learn (Isolation Forest) · Matplotlib · traitement par blocs · pytest · HTML/JavaScript

---
© 2025-2026 Linda Ben Rais. Tous droits réservés : consultation libre, aucune réutilisation sans accord écrit (voir [LICENSE](../LICENSE)).
