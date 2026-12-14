# Chaleur en France : ce que disent toutes les mesures horaires de Météo-France

Météo-France publie en open data toutes les mesures horaires de ses stations : température, humidité, vent, pluie, heure par heure, depuis 1950. Ce projet les lit **toutes : 512 millions de mesures horaires de 5 635 stations, 918 fichiers, 14,7 Go compressés**, avec DuckDB, dans GitHub Actions, en un peu plus de 13 minutes. Il compte les heures de forte chaleur, les nuits tropicales et la chaleur humide, et mesure leur évolution depuis 1991.

**[Tableau de bord](https://freedat.github.io/MyProjects/chaleur-france/docs/)**

## Résultats

Les tendances portent sur un **panel fixe de 398 stations de métropole**, bien mesurées chaque été (juin à septembre, au moins 80 % des heures) au moins 32 étés sur 35 entre 1991 et 2025. Sans ce panel, la chaleur semblerait évoluer au gré des ouvertures et fermetures de stations.

### La forte chaleur a doublé en une génération

| Par station et par an | 1991-2000 | 2016-2025 | Rapport | Tendance par décennie (Theil-Sen) | Mann-Kendall |
|---|---:|---:|---:|---:|---:|
| Heures à 30 °C et plus | 64,5 | 147,5 | **× 2,3** | +28,1 h (11,7 à 44,7) | p = 0,001 |
| Heures à 35 °C et plus | 2,6 | 17,4 | **× 6,8** | +3,5 h (1,5 à 5,7) | p < 0,001 |
| Jours à 30 °C et plus | 14,5 | 27,7 | × 1,9 | +4,8 j (2,3 à 7,1) | p < 0,001 |
| Nuits tropicales (minimale ≥ 20 °C) | 3,1 | 7,0 | × 2,2 | +1,4 nuit (0,6 à 2,0) | p < 0,001 |
| Heures de chaleur humide (température humide ≥ 24 °C) | 10,9 | 15,4 | × 1,4 | +1,5 h (−0,7 à 3,9) | p = 0,21 |

- Les heures à 35 °C et plus, rares dans les années 1990, sont **près de sept fois plus fréquentes** aujourd'hui.
- La hausse est générale : les heures à 30 °C augmentent significativement dans **330 stations du panel sur 398**, les nuits tropicales dans 179. Elle est la plus forte en Provence, dans la basse vallée du Rhône et en Corse (plus de 100 heures à 30 °C supplémentaires par décennie au Luc, à Aix-en-Provence, Nîmes ou Figari), la plus faible sur les côtes de Bretagne et de la Manche.
- La chaleur humide, celle qui empêche le corps de se refroidir, augmente aussi, mais sans tendance significative sur 35 ans : l'air chaud des canicules récentes est souvent sec.

### 2026, été hors norme

L'été 2026, pas encore dans les tendances 1991-2025, dépasse tout ce que la série contient : **421 heures à 30 °C et plus par station**, contre 242 en 2003 et 236 en 2022, 93 heures à 35 °C (56 en 2003), 61 jours à 30 °C (39 en 2003), 19 nuits tropicales (11 en 2003).

Les trois journées les plus chaudes depuis 1991 sur le panel sont toutes de 2026 : **24 juin (37,5 °C de maximale moyenne), 23 juin et 13 août (37,1 °C)**, devant le 5 août 2003 (37,0 °C). Météo-France a fait le même constat avec son indicateur thermique national.

### Contrôle : le classement des années retrouve celui de Météo-France

Écart de la température moyenne annuelle à la normale 1991-2020, moyenné sur le panel :

| Rang | Année | Écart |
|---:|---|---:|
| 1 | 2022 | +1,56 °C |
| 2 | 2023 | +1,36 °C |
| 3 | 2020 | +1,13 °C |
| 4 | 2025 | +1,09 °C |
| 5 | 2018 | +0,93 °C |
| 6 | 2024 | +0,91 °C |

Météo-France classe 2025 au 4e rang des années les plus chaudes depuis 1900, derrière 2022, 2023 et 2020, et cite 2018 et 2024 à égalité juste derrière : les quatre premières places sont identiques, avec 398 stations au lieu de son indicateur à 30 stations.

## Méthode

| Étape | Fichier | Détail |
|---|---|---|
| Données | `src/donnees.py` | Liste des fichiers par l'API de data.gouv.fr (un fichier par département et par décennie), téléchargement, lecture par DuckDB, résumé par station et par année, et par station et par jour de mai à septembre, puis suppression ; seuls les fichiers modifiés par Météo-France sont relus d'une semaine à l'autre |
| Définitions | `src/donnees.py` | Maximale du jour de 6 h à 6 h UTC le lendemain, minimale de 18 h la veille à 18 h UTC, comme Météo-France, avec au moins 18 heures mesurées ; température humide par la formule de Stull (2011) |
| Analyses | `src/analyses.py` | Panel fixe de stations, tendance de Theil-Sen et test de Mann-Kendall au niveau national et par station, comparaison des décennies, journées les plus chaudes, anomalies annuelles |
| Restitution | `docs/index.html` | Séries par indicateur, carte des tendances par station, journées les plus chaudes, contrôle par le classement des années |
| Qualité | `tests/` | 4 tests : définitions des maximales et minimales, formule de Stull, sélection du panel, pente de Theil-Sen |

```bash
pip install -r requirements.txt
python src/donnees.py      # environ 15 minutes, 14,7 Go téléchargés au fil de l'eau
python src/analyses.py
pytest -q
```

Le workflow `.github/workflows/chaleur-france.yml` tourne chaque lundi, ne relit que les fichiers mis à jour et publie les résultats.

## Limites

- Ce sont des mesures sous abri, à 1,5 m du sol : elles ne disent rien de la chaleur ressentie en ville, au soleil ou dans un logement.
- Les mesures horaires anciennes sont rares : avant 1991, trop peu de stations ont des étés complets pour une tendance fiable.
- Une station peut changer d'environnement (urbanisation, déplacement de quelques mètres) sans changer d'identifiant. Le panel limite l'effet des ouvertures et fermetures, pas celui-là.

Données : Météo-France, données climatologiques de base horaires, Licence Ouverte 2.0.

---
© 2025-2026 Linda Ben Rais. Tous droits réservés : consultation libre, aucune réutilisation sans accord écrit (voir [LICENSE](../LICENSE)).
