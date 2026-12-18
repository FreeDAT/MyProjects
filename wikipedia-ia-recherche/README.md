# Les réponses IA de Google envoient-elles moins de lecteurs à Wikipédia ?

Google a lancé ses aperçus IA (AI Overviews) à des dates différentes selon les pays : en mai 2024 aux États-Unis, en août 2024 au Royaume-Uni, en Inde et au Mexique, en octobre 2024 dans plus de 100 pays (dont presque toute l'Amérique latine), le 25 mars 2025 en Allemagne, en Espagne, en Italie et en Pologne, le 22 juillet 2026 en France. Ce décalage forme une expérience naturelle.

Ce projet la mesure sur le **clickstream mensuel de Wikipédia**, qui dit d'où vient chaque lecteur de chaque article (moteur de recherche, lien interne, accès direct…), dans sept langues depuis janvier 2018 : **749 fichiers, 6,0 milliards de lignes, 79 Go compressés**, lus avec DuckDB dans GitHub Actions en 1 h 40.

> **In English.** Google rolled out AI Overviews at different dates by country: a natural experiment. Measured on Wikipedia's monthly clickstream in seven languages since 2018 (6.0 billion rows, 79 GB, read with DuckDB in GitHub Actions in 1 h 40), with a difference-in-differences break design and placebo tests: −10.7% search-referred visits for English Wikipedia after the US launch, −6.7% for French after July 2026.

**[Tableau de bord](https://freedat.github.io/MyProjects/wikipedia-ia-recherche/docs/)**

## Résultats

### Les visites venues des moteurs de recherche reculent partout

| Pages vues venues d'un moteur de recherche, janvier à novembre | 2019 | 2023 | 2026 | 2026 contre 2023 |
|---|---:|---:|---:|---:|
| Anglais | 34,0 Md | 35,1 Md | 28,3 Md | −19 % |
| Espagnol | 7,1 Md | 5,4 Md | 3,0 Md | −45 % |
| Russe (pas d'aperçus IA) | 4,4 Md | 5,0 Md | 3,1 Md | −39 % |
| Allemand | 4,6 Md | 4,0 Md | 3,3 Md | −18 % |
| Français | 3,9 Md | 3,7 Md | 3,1 Md | −15 % |
| Italien | 3,0 Md | 2,6 Md | 1,9 Md | −26 % |
| Polonais | 1,6 Md | 1,3 Md | 0,9 Md | −26 % |

La baisse touche aussi le russe, où Google ne propose pas d'aperçus IA : comparer 2026 à 2023 ne suffit pas à mesurer leur effet. Les agents conversationnels, le reclassement par Wikimedia de robots qui se faisaient passer pour des humains (2025) et le recul général des pages vues jouent aussi. La part des lecteurs arrivés par un moteur de recherche, elle, reste stable (62 % pour le français en novembre 2026).

### L'effet des aperçus IA : de −7 % à −11 % de visites venues de la recherche

Chaque comparaison oppose une langue où les aperçus IA arrivent à une langue où ils n'arrivent pas encore (ou sont déjà là), sur l'écart de croissance d'une année sur l'autre des visites venues des moteurs de recherche. La **rupture** est l'écart après le lancement moins l'écart des 12 mois précédents ; le **placebo** refait le calcul un an plus tôt, sans lancement, et doit être nul.

| Comparaison | Mois après | Rupture | Placebo | Placebo nul |
|---|---:|---:|---:|:---:|
| Anglais (lancement américain de mai 2024) contre français | 9 | **−10,7 %** (−13,4 à −8,0) | −0,6 % (−3,7 à +2,5) | ✓ |
| Français (juillet 2026) contre allemand, espagnol, italien, polonais, déjà équipés | 4 | **−6,7 %** (−9,3 à −4,0) | +3,0 % (−0,6 à +6,8) | ✓ |
| Italien (mars 2025) contre français | 12 | −3,7 % (−7,7 à +0,4) | +0,3 % | ✓ |
| Polonais (mars 2025) contre français | 12 | −2,3 % (−6,9 à +2,5) | −0,1 % | ✓ |
| Allemand, espagnol, italien, polonais (mars 2025) contre français | 12 | −5,0 % (−7,9 à −2,2) | −4,1 % (−6,2 à −2,0) | ✗ |
| Allemand contre français | 12 | −6,4 % | +6,3 % | ✗ |
| Espagnol contre français | 12 | −7,6 % | −20,6 % | ✗ |
| Placebo : français contre russe en mars 2025, sans lancement | 12 | +19,5 % | | ✗ |

- Les deux comparaisons les plus nettes passent le placebo : la Wikipédia en anglais perd **10,7 %** de visites venues de la recherche face à la française après le lancement américain (étendu en cours de période au Royaume-Uni, à l'Inde puis à plus de 100 pays), et la française en perd **6,7 %** face aux langues déjà équipées dans les quatre mois qui suivent son propre lancement.
- La vague de mars 2025 va dans le même sens pour l'italien et le polonais, sans être significative. Pour l'espagnol, l'essentiel des lecteurs vit en Amérique latine, où les aperçus IA sont arrivés dès août et octobre 2024 : l'année « avant » mars 2025 est déjà traitée, d'où un placebo de −20,6 %. Pour l'allemand, l'écart avec le français bougeait déjà fortement l'année d'avant : impossible de conclure.
- La Wikipédia en russe semblait le témoin idéal, puisque Google n'y propose pas d'aperçus IA. Le placebo la disqualifie : en mars 2025, sans aucun lancement, le français gagne 19,5 % sur le russe. Elle est écartée.

## Méthode

| Étape | Fichier | Détail |
|---|---|---|
| Données | `src/donnees.py` | Liste des mois disponibles, téléchargement de chaque fichier (une langue, un mois) sur dumps.wikimedia.org ou ses miroirs, trois en parallèle, avec reprise ; lecture par DuckDB ; pages vues par provenance et 100 articles les plus visités depuis la recherche ; fichier supprimé ; résumés mis en cache, seuls les nouveaux mois sont relus |
| Analyses | `src/analyses.py` | Série mensuelle de l'écart de croissance sur un an (traitées moins témoins), effet après le lancement, tendance des 12 mois précédents, rupture, placebo un an plus tôt, erreurs-types de Newey-West ; la comparaison avec l'anglais s'arrête en février 2025, avant la vague européenne |
| Restitution | `docs/index.html` | Série de chaque comparaison autour de son lancement, tableau des effets et des placebos, recul par langue, part des lecteurs venus de la recherche, articles les plus atteints depuis la recherche |
| Qualité | `tests/` | 3 tests : résumé par provenance d'un petit fichier clickstream, effet injecté retrouvé, aucun effet sans lancement |

```bash
pip install -r requirements.txt
python src/donnees.py      # 79 Go téléchargés au fil de l'eau, environ 1 h 40
python src/analyses.py
pytest -q
```

Le workflow `.github/workflows/wikipedia-ia-recherche.yml` tourne chaque mois, à la publication du clickstream, et ne télécharge que le nouveau mois.

## Limites

- « Moteurs de recherche » regroupe Google et les autres ; Google en représente l'essentiel en Europe et aux États-Unis.
- Une langue n'est pas un pays : la Wikipédia en anglais est lue dans le monde entier, celle en espagnol surtout en Amérique latine, équipée dès 2024, bien avant l'Espagne. Les effets mesurés sont donc des effets moyens, dilués.
- Le clickstream ne garde que les paires vues au moins 10 fois dans le mois : les articles très peu lus échappent au comptage.
- En 2025, Wikimedia a revu sa détection des robots : certains mois de 2025 ne sont pas comparables à ceux d'avant, d'où la prudence sur la vague de mars 2025.

Données : Wikimedia Foundation, clickstream de Wikipédia, CC0.

---
© 2025-2026 Linda Ben Rais. Tous droits réservés : consultation libre, aucune réutilisation sans accord écrit (voir [LICENSE](../LICENSE)).
