# Îlots de chaleur : les plus modestes vivent-ils dans les quartiers les plus chauds ?

Les épisodes de chaleur frappent plus durement les personnes âgées, les jeunes enfants et les ménages modestes, souvent moins bien logés. Ce projet croise la **température de surface mesurée par satellite** avec les **revenus et l'âge des habitants au carreau de 200 m**, sur Marseille et les communes voisines (1,1 million d'habitants), pour mesurer qui est exposé et où agir en priorité.

**[Carte interactive](https://freedat.github.io/MyProjects/ilots-de-chaleur-marseille/docs/)** : chaleur, niveau de vie, végétation et zones prioritaires, carreau par carreau.

## Résultats

- **Un gradient social net** : la température de surface décroît régulièrement avec le niveau de vie. Les 10 % d'habitants les plus modestes vivent sur des sols plus chauds de **+3,4 °C** par rapport à la médiane de la zone, les 10 % les plus aisés de +0,4 °C, soit **2,9 °C d'écart** (intervalles de confiance par bootstrap spatial).
- Exposition moyenne : **+3,3 °C** pour les 20 % les plus modestes, **+0,8 °C** pour les 20 % les plus aisés ; +2,5 °C pour les enfants de moins de 4 ans, +2,1 °C pour les 65 ans et plus.
- **La végétation n'explique pas tout** : à végétation, bâti, relief et distance à la mer comparables, un écart-type de revenu en moins reste associé à +0,70 °C. **À l'intérieur d'un même arrondissement ou d'une même commune, l'effet tombe à +0,24 °C** : l'inégalité se joue surtout entre quartiers.
- **Zones prioritaires** : 187 carreaux sont à la fois parmi les 20 % les plus chauds et les 20 % les plus modestes. Ils abritent **85 557 habitants**, dont 11 902 personnes de 65 ans ou plus et 5 115 enfants de moins de 4 ans, surtout dans les 14e, 3e, 15e et 13e arrondissements de Marseille et à Vitrolles. Leur végétation est plus rare (NDVI moyen 0,24 contre 0,32).
- **Ce que la végétation peut apporter** : à caractéristiques égales, +0,1 de NDVI est associé à 0,4 °C de moins (de 0,0 à 0,7 °C) ; à l'intérieur d'une même commune, à 0,7 °C de moins. C'est une association, pas un effet causal démontré, mais elle donne un ordre de grandeur pour un plan de végétalisation.

| Modèle (effet d'un écart-type de revenu, en °C) | Effet | R² |
|---|---:|---:|
| Revenu seul | −0,76 ± 0,10 | 0,24 |
| + végétation (NDVI) et bâti (NDBI) | −0,61 ± 0,13 | 0,36 |
| + relief, distance à la mer, densité | −0,70 ± 0,14 | 0,42 |
| + comparaison dans la même commune (50 communes et arrondissements) | −0,24 ± 0,09 | 0,48 (intra) |

## Méthode

1. **Satellite** (`src/satellite.py`) : 36 images Landsat 8 et 9 d'été (15 juin - 31 août, 2022 à 2025) lues à distance via le catalogue STAC de Microsoft Planetary Computer ; nuages, ombres et eau masqués pixel par pixel (bande qualité). Chaque image est ramenée à son **écart à la médiane de la zone ce jour-là**, ce qui neutralise la météo de chaque date, puis les écarts sont moyennés. Végétation (NDVI) et bâti (NDBI) issus des mêmes images, relief du modèle Copernicus à 30 m.
2. **Carreaux INSEE** (`src/carreaux.py`) : Filosofi 2021 au carreau de 200 m (revenus, âges, logements), identifiants décodés en projection européenne LAEA, rasters échantillonnés en 9 points par carreau.
3. **Analyse** (`src/inegalites.py`) : dixièmes d'habitants (et non de carreaux), bootstrap par blocs de 1 km, moindres carrés pondérés par la population avec erreurs groupées par carreau de 1 km, effets fixes de commune, indice de Moran.

```bash
pip install -r requirements.txt
python src/satellite.py      # images Landsat et relief
python src/carreaux.py       # données INSEE et rattachement
python src/inegalites.py     # analyse, tableau de bord
pytest -q
```


## Projet QGIS

Les carreaux sont aussi livrés sous forme de **projet QGIS** prêt à ouvrir, construit en PyQGIS dans GitHub Actions (`qgis/construire_projet.py`, workflow `ilots-qgis.yml`) :

- `qgis/carreaux_chaleur.gpkg` : GeoPackage des 6 067 carreaux de 200 m (ETRS89-LAEA, EPSG:3035) avec leurs attributs ;
- `qgis/ilots_de_chaleur.qgz` : projet avec une symbologie graduée sur l'écart de température (classes symétriques autour de zéro) et une couche à règles qui entoure les 187 carreaux prioritaires ;
- `qgis/carte_ilots_de_chaleur.pdf` et `.png` : la mise en page A4 (carte, légende, échelle, sources) exportée automatiquement.

![Mise en page QGIS](qgis/carte_ilots_de_chaleur.png)

## Limites

- La température de surface (sols, toits) n'est pas la température de l'air ressentie, mais elle en est un bon indicateur l'après-midi, à l'heure du passage du satellite (vers 11 h).
- Les résidus restent spatialement corrélés (indice de Moran de 0,64) : les erreurs groupées par carreau de 1 km et par commune en tiennent compte en partie, et les intervalles de confiance sont à lire comme des ordres de grandeur.
- Les carreaux de moins de 11 ménages ont des revenus imputés par l'INSEE ; ceux de moins de 20 habitants sont exclus.

Sources : USGS / NASA Landsat (Microsoft Planetary Computer) ; Copernicus DEM ; INSEE, [Filosofi 2021 au carreau de 200 m](https://www.insee.fr/fr/statistiques/8735162).

---
© 2025-2026 Linda Ben Rais. Tous droits réservés : consultation libre, aucune réutilisation sans accord écrit (voir [LICENSE](../LICENSE)).
