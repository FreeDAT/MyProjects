# Le DPE fait-il le prix ? La valeur verte des logements dans les Bouches-du-Rhône

Combien vaut un bon diagnostic de performance énergétique, et combien coûte un mauvais ? Ce projet relie **98 073 ventes de logements** (DVF 2022-2025) à **483 119 diagnostics** de l'ADEME, sans identifiant commun, puis mesure l'effet de l'étiquette sur le prix **à caractéristiques égales** avec un modèle hédonique.

![Valeur verte](outputs/valeur_verte.png)

## Résultats clés

| Étiquette | Effet sur le prix vs D | Intervalle de confiance à 95 % | Sur un bien médian (216 000 €) |
|---|---:|---:|---:|
| A | **+5,5 %** | +2,4 % à +8,8 % | +11 900 € |
| B | **+7,7 %** | +5,8 % à +9,8 % | +16 700 € |
| C | **+4,4 %** | +3,0 % à +5,7 % | +9 400 € |
| E | −1,3 % | −3,3 % à +0,7 % | non significatif |
| F | −0,9 % | −4,5 % à +2,8 % | non significatif |
| G | +4,6 % | −2,5 % à +12,2 % | non significatif |

- Dans ce département au climat doux, la valeur verte est surtout une **prime pour les bons DPE** : un logement classé B se vend **7,7 % plus cher** qu'un logement D comparable.
- **Pas de décote nette des passoires** : les étiquettes E, F et G ne se distinguent pas de D. Les passoires ne représentent d'ailleurs que **4 %** du parc diagnostiqué.
- **La comparaison brute est trompeuse** : au m², les G se vendent plus cher que les D, parce qu'ils sont en moyenne bien plus petits (42 m² contre 64 m²).
- Passer de E à C, le saut typique d'une rénovation, vaut environ **12 200 €** sur un bien médian : c'est un plafond de rentabilité pour une rénovation financée à la revente.
- **Robuste** : les conclusions tiennent avec 5 règles d'appariement différentes (`outputs/robustesse.csv`).

## Méthode

1. **Appariement sans identifiant commun** : moins de 30 m entre la parcelle et l'adresse du DPE (conversion Lambert-93 → GPS codée à la main), surface à ±3 %, DPE établi dans les 24 mois avant la vente, et un seul DPE candidat pour éviter de confondre deux appartements semblables. Résultat : 15 370 ventes appariées.
2. **Modèle hédonique** : log(prix au m²) expliqué par l'étiquette, avec effets fixes de commune, d'époque de construction et de trimestre, la surface et le type de bien. Moindres carrés avec **erreurs-types robustes (HC1)** codées en NumPy.
3. **Analyse de sensibilité** aux règles d'appariement.

## Tableau de bord interactif

👉 **[Ouvrir le simulateur](https://freedat.github.io/MyProjects/dpe-valeur-verte/docs/)**

Choisissez une commune, un type de bien, une surface et une étiquette : le simulateur estime la valeur du logement et ce que rapporterait une meilleure étiquette. Il n'applique que les effets statistiquement significatifs.

## Notebook d'exploration

[`notebooks/exploration.ipynb`](notebooks/exploration.ipynb) : parc diagnostiqué, appariement, piège de la comparaison brute, modèle hédonique, robustesse et traduction business.

## Lancer le projet

```bash
pip install -r requirements.txt
python src/valeur_verte.py   # télécharge DVF (13) et les DPE via l'API ADEME, appariement, modèle, graphiques
python src/dashboard.py      # simulateur docs/index.html
pytest -q
```

## Tests

`pytest` vérifie la projection Lambert-93, les règles d'appariement (distance, surface, date, ambiguïté) et que le modèle retrouve un effet connu sur des données simulées.

## Limites et pistes

- Seules 16 % des ventes sont appariées ; les ventes de passoires sont peu nombreuses (moins de 600).
- Étendre l'analyse à des départements plus froids pour comparer les décotes, et suivre l'effet du calendrier d'interdiction de louer les logements G (2025) puis F (2028).

## Stack

Python · pandas · NumPy · SciPy (cKDTree) · économétrie (régression hédonique, erreurs robustes) · API ADEME · pytest · HTML/JavaScript

---
© 2025-2026 Linda Ben Rais. Tous droits réservés : consultation libre, aucune réutilisation sans accord écrit (voir [LICENSE](../LICENSE)).
