# Prédire le prix au m² des appartements à Marseille

Modèle de machine learning qui estime le prix au m² d'un appartement à partir des **ventes réelles** enregistrées par l'administration fiscale (DVF), avec une chaîne complète : collecte, nettoyage, ingénierie de variables, comparaison de modèles et explicabilité.

![Modèle](outputs/modele.png)

## Résultats clés

Ventes d'appartements à Marseille en 2024 (8 719 ventes après nettoyage, sur 81 098 lignes DVF des Bouches-du-Rhône) :

| Modèle | Erreur moyenne (validation croisée) | R² |
|---|---:|---:|
| Référence (prix médian) | 1 088 €/m² | 0,00 |
| Ridge | 809 €/m² | 0,40 |
| Gradient Boosting | 719 €/m² | 0,49 |
| **Random Forest** | **698 €/m²** | **0,51** |

- Sur le jeu de test, la Random Forest se trompe en moyenne de **687 €/m²** (R² 0,53), soit **37 % d'erreur en moins** que la référence.
- La **localisation** explique l'essentiel du prix : latitude et longitude sont, de loin, les variables les plus importantes, devant la surface et la distance au Vieux-Port.
- Limite assumée : DVF ne contient ni l'étage, ni l'état, ni la vue, ce qui plafonne la précision de tout modèle fondé sur ces seules données.

## Ce que montre le projet

- **Nettoyage de données réelles** : ventes multi-lots exclues, surfaces et prix aberrants filtrés (1er et 99e centiles), journal du nettoyage dans `outputs/resultats.json`.
- **Ingénierie de variables** : arrondissement, distance au Vieux-Port (haversine), surface par pièce, tendance temporelle.
- **Comparaison rigoureuse de modèles** : référence naïve (médiane), Ridge, Random Forest et Gradient Boosting, en validation croisée à 5 plis, puis évaluation sur un jeu de test jamais vu.
- **Explicabilité** : importance des variables par permutation.
- **Restitution** : carte des prix, prix médian par arrondissement, graphique réel/prédit.

## Données

- **Demandes de valeurs foncières géolocalisées (DVF)**, Etalab / DGFiP, [data.gouv.fr](https://www.data.gouv.fr). Le script télécharge les ventes des Bouches-du-Rhône pour les années choisies.

## Lancer le projet

```bash
pip install -r requirements.txt
python src/pipeline.py                        # ventes 2024
python src/pipeline.py --annees 2023 2024     # plusieurs années
```

Résultats dans `outputs/` :

| Fichier | Contenu |
|---|---|
| `resultats.json` | journal de nettoyage, scores en validation croisée, scores sur le test, importances |
| `modele.png` | prix réel vs prédit, importance des variables |
| `prix_par_arrondissement.png` | prix médian au m² par arrondissement |
| `carte_prix.png` | carte des ventes colorées par prix au m² |

![Carte des prix](outputs/carte_prix.png)

## Métriques

- **MAE** (erreur absolue moyenne, en €/m²) : directement lisible par un non-spécialiste.
- **MAPE** : erreur relative moyenne.
- **R²** : part de la variance expliquée.

Le modèle de référence (médiane) sert de plancher : un modèle n'est utile que s'il fait nettement mieux.

## Tableau de bord interactif

Estimateur de prix : choisissez l'arrondissement, la surface et le nombre de pièces, et obtenez l'estimation du modèle avec sa fourchette d'erreur, comparée à la distribution des ventes du quartier.

👉 **[Ouvrir le tableau de bord](https://freedat.github.io/MyProjects/prix-immobilier-marseille-ml/docs/)**

Le fichier `docs/index.html` est une page autonome, sans serveur ni dépendance. Pour la régénérer : `python src/dashboard.py`.

## Notebook d'exploration

[`notebooks/exploration.ipynb`](notebooks/exploration.ipynb) raconte l'analyse pas à pas, avec ses graphiques et ses conclusions : nettoyage des données DVF, distribution des prix, écarts entre arrondissements, effet de la surface, comparaison de 4 modèles en validation croisée et analyse des erreurs par arrondissement et par niveau de prix. Il est généré depuis `notebooks/exploration.py`, lisible et versionnable.

## Tests

`pytest` vérifie règles de nettoyage (lots multiples, dépendances, ventes hors Marseille, surfaces aberrantes), ingénierie de variables et entraînement de chaque modèle. Ils tournent automatiquement sur GitHub à chaque modification (GitHub Actions, `.github/workflows/tests.yml` à la racine du dépôt).

```bash
pytest -q
```

## Pistes d'amélioration

- Ajouter l'étage, la présence d'un extérieur ou le DPE en croisant avec la base des diagnostics de l'ADEME.
- Variables de voisinage : distance au métro ou au tram (GTFS), écoles, revenus médians INSEE par IRIS.
- Validation temporelle (entraîner sur 2021–2023, tester sur 2024) pour mesurer la dérive du marché.

## Stack

Python · pandas · NumPy · scikit-learn · Matplotlib · open data · pytest · GitHub Actions · HTML/JavaScript

---
© 2025-2026 Linda Ben Rais. Tous droits réservés : consultation libre, aucune réutilisation sans accord écrit (voir [LICENSE](../LICENSE)).
