# La végétation de Marseille vue par satellite (Sentinel-2)

Analyse d'**images satellites Copernicus Sentinel-2** pour mesurer l'évolution de la végétation de Marseille et de ses massifs entre l'été 2017 et l'été 2025 : recherche d'images dans un catalogue STAC, lecture à distance des seules bandes utiles, masquage des nuages, **indice de végétation NDVI**, composites médians et détection des changements.

![Variation du NDVI](outputs/variation_ndvi.png)

## Résultats clés

- **404 km²** de terres analysées à **10 m** de résolution, à partir de **32 images** d'été peu nuageuses (16 par année, sur deux tuiles Sentinel-2).
- La végétation dense (NDVI > 0,4) passe de **205 km² en 2017 à 221 km² en 2025 (+8 %)** ; le NDVI moyen passe de 0,404 à 0,422.
- **9,4 km² de végétation perdue** et **11,2 km² gagnés**.
- La plus forte perte, au nord-ouest, correspond à l'**incendie du 8 juillet 2025** entre Les Pennes-Mirabeau et L'Estaque (environ 750 hectares selon la préfecture) : les 10 mailles de 500 m les plus touchées s'y trouvent toutes.
- Au sud, la végétation **repousse** sur la zone brûlée en **septembre 2016** entre Luminy et la Gineste (environ 390 hectares).

## Un piège évité : le décalage radiométrique de 2022

Depuis janvier 2022 (chaîne de traitement ESA 04.00), les réflectances Sentinel-2 sont décalées de **+1 000**. Sans correction, la première version du calcul affichait une chute de végétation de **75 %**, totalement fausse. Le code lit la version de traitement de chaque image et applique la correction : la végétation progresse en réalité de 8 %. Contrôler la cohérence des résultats avant de conclure fait partie du travail.

## Méthode

1. **Recherche** : catalogue STAC de Microsoft Planetary Computer, images Sentinel-2 L2A de juin à août, moins de 10 % de nuages.
2. **Lecture** à distance des bandes rouge (B04), proche infrarouge (B08) et classification de scène (SCL), uniquement sur l'emprise de Marseille (fichiers Cloud Optimized GeoTIFF), sur une grille commune UTM 31N à 10 m.
3. **Masquage** : seuls les pixels de végétation, de sol nu ou non classés sont gardés (nuages, ombres, eau et neige exclus).
4. **NDVI** = (PIR − Rouge) / (PIR + Rouge), puis **composite médian** de 16 images par été.
5. **Changements** : surfaces de végétation dense (NDVI > 0,4), pertes et gains (variation de plus de 0,15) et mailles de 500 m les plus touchées.

## Tableau de bord interactif

👉 **[Ouvrir le comparateur avant / après](https://freedat.github.io/MyProjects/vegetation-satellite-marseille/docs/)**

Faites glisser la souris sur la carte pour comparer l'été 2017 et l'été 2025, ou affichez la carte des variations.

## Lancer le projet

```bash
pip install -r requirements.txt
python src/ndvi.py --annees 2017 2025
pytest -q
```

Le calcul tourne sur GitHub Actions, qui publie les cartes et les statistiques.

## Pistes

- Croiser avec les contours des arrondissements et l'indicateur de revenu de l'INSEE pour mesurer l'accès aux espaces verts.
- Suivre chaque année la repousse après l'incendie de 2025.
- Ajouter la température de surface (Landsat) pour cartographier les îlots de chaleur.

## Stack

Python · imagerie satellite (Sentinel-2, Copernicus) · STAC · rasterio · NumPy · Cloud Optimized GeoTIFF · Matplotlib · GitHub Actions · HTML/JavaScript

---
© 2025-2026 Linda Ben Rais. Tous droits réservés : consultation libre, aucune réutilisation sans accord écrit (voir [LICENSE](../LICENSE)).
