# Jumeau numérique d'un quartier de Marseille : soleil et chaleur

Saint-Mauront et la Belle de Mai, dans le 3e arrondissement de Marseille, forment le carré de 1,2 km le plus chaud et le plus modeste de la ville d'après le projet [îlots de chaleur](../ilots-de-chaleur-marseille) : environ 19 000 habitants, une surface plus chaude de 4 °C que la médiane de Marseille, un niveau de vie médian d'environ 15 000 € par an.

Ce jumeau reconstruit le quartier en 3D, **mètre carré par mètre carré (2,6 millions de cellules), à partir du LiDAR HD de l'IGN**, puis y rejoue le soleil d'une année type heure par heure : ombres portées, énergie reçue par chaque toit, rues écrasées de soleil en juillet. Il teste deux scénarios : des panneaux solaires sur les toits favorables, et 600 arbres plantés dans les rues les plus exposées.

**[Tableau de bord 3D](https://freedat.github.io/MyProjects/jumeau-soleil-chaleur-marseille/docs/)**

## Résultats

### Contrôle : le calcul du soleil retrouve PVGIS

Les toits que le jumeau trouve entièrement dégagés (20 ha) reçoivent en médiane **1 661 kWh/m² par an**, contre **1 691 kWh/m²** pour une surface horizontale dégagée selon PVGIS, l'outil de référence de la Commission européenne (−1,8 %). L'année type utilisée en contient 1 674 : l'écart restant vient du ciel en partie masqué même sur un toit dégagé.

### Les toits : une centrale solaire en puissance

| Toits du quartier | |
|---|---:|
| Bâtiments | 4 777 |
| Surface de toits | 53,4 ha |
| Surface recevant au moins 1 100 kWh/m² par an | 45,0 ha (84 %) |
| Puissance installable (60 % de cette surface, 200 Wc/m²) | 54 MWc |
| Production possible | **65 GWh par an** |
| Production par habitant | 3 400 kWh par an |

- Un kWc installé sur un toit typique du quartier produirait environ 1 090 kWh par an, moins que les 1 325 kWh d'un toit parfaitement dégagé selon PVGIS : les ombres des immeubles voisins comptent.
- Ce potentiel suppose des toits plats ou peu pentus, sans tenir compte des cheminées, des structures ni de l'état des charpentes : c'est un plafond technique, pas un gisement réaliste.

### Les rues : beaucoup de soleil, et des arbres qui n'y suffisent pas

| Rues en juillet, entre 10 h et 18 h | Aujourd'hui | Avec 600 arbres |
|---|---:|---:|
| Plein soleil par jour, rue moyenne | 5,9 h | 5,6 h |
| Part des rues au soleil 6 h ou plus | 57 % | 50 % |

- Une rue moyenne du quartier reste en plein soleil près de **6 heures par jour en juillet** : les rues sont larges (on voit 66 % du ciel depuis la chaussée) et les arbres, qui couvrent 20 % du quartier, sont surtout en cœur d'îlot.
- 600 arbres de 8 m, plantés là où la rue est le plus exposée, retirent en moyenne 20 minutes de soleil par jour et font passer de 57 % à 50 % la part des rues exposées 6 heures ou plus. Pour changer vraiment l'exposition, il faudrait bien davantage d'arbres, ou des ombrières.

### La chaleur au sol : le ciel ouvert et le bâti dominent

La température de surface de 51 scènes Landsat d'été (2022-2025), à 30 m, est comparée à la composition de chaque pixel :

| Effet de 10 points de plus sur la température de surface | Estimation (intervalle à 95 %) |
|---|---:|
| Part de ciel visible | +0,24 °C (± 0,06) |
| Part de bâti | +0,10 °C (± 0,04) |
| Part d'arbres | +0,05 °C (± 0,07), non significatif |

- Le soleil reçu au sol selon le jumeau est corrélé à la chaleur mesurée par Landsat (**r = 0,30**) : les deux mesures, indépendantes, racontent la même chose.
- À cette échelle, l'effet rafraîchissant des arbres n'est pas mesurable : la bande thermique de Landsat est mesurée à 100 m, et la canopée est trop dispersée. Le scénario de plantation est donc chiffré en ombre, pas en degrés.

## Méthode

| Étape | Fichier | Détail |
|---|---|---|
| Données | `src/donnees.py` | Modèles numériques de surface, de terrain et de hauteur LiDAR HD à 1 m (Géoplateforme, une requête par couche), bâtiments BD TOPO, année météorologique type et production de référence PVGIS, température de surface Landsat 8 et 9 (Planetary Computer), carreaux Insee |
| Horizon | `src/soleil.py` | Hauteur de l'horizon dans 72 directions jusqu'à 200 m pour chaque cellule, depuis le toit ou à 1,5 m du sol, sur le modèle de surface (bâtiments et arbres) ; code compilé avec Numba |
| Soleil | `src/soleil.py` | Position du soleil heure par heure (formules de la NOAA), heures regroupées par position (2° d'azimut, 1° de hauteur) ; direct reçu si le soleil est au-dessus de l'horizon, diffus pondéré par la part de ciel visible |
| Toits et rues | `src/soleil.py` | Toits favorables à partir de 1 100 kWh/m² par an, rendement tiré de PVGIS ; heures de plein soleil en juillet (rayonnement direct supérieur à 200 W/m²) |
| Chaleur | `src/soleil.py` | Écart à la médiane du carré pour chaque scène Landsat, moyenne des étés 2022-2025, régression sur la part d'arbres, de bâti et de ciel visible à 30 m (erreurs robustes) |
| Arbres | `src/soleil.py` | 600 arbres de 8 m (couronne de 6 m), espacés de 9 m, à 3 m au moins des façades, sur les cellules de rue les plus exposées ; horizons et ombres recalculés |
| Restitution | `docs/index.html` | Carte 3D (MapLibre) : ombres du 21 juin et du 21 décembre heure par heure, soleil annuel, rues en juillet avant et après plantation, chaleur au sol |
| Qualité | `tests/` | 4 tests : position du soleil, horizon et ombre d'un mur, régression, placement des arbres |

```bash
pip install -r requirements.txt
python src/donnees.py
python src/soleil.py      # quelques minutes : deux calculs d'horizon sur 2,6 millions de cellules
pytest -q
```

## Limites

- Les toits sont traités comme horizontaux : un toit en pente exposé au sud reçoit davantage, exposé au nord moins.
- Le LiDAR date de son vol : un immeuble démoli ou un arbre abattu depuis y figure encore.
- La chaleur au sol n'est pas la chaleur de l'air ni la chaleur ressentie : un piéton à l'ombre d'un arbre a plus frais que ce que montre un pixel de 30 m.

Données : IGN (LiDAR HD, BD TOPO), Commission européenne (PVGIS), USGS et NASA (Landsat, via Microsoft Planetary Computer), Insee (Filosofi 2021).

---
© 2025-2026 Linda Ben Rais. Tous droits réservés : consultation libre, aucune réutilisation sans accord écrit (voir [LICENSE](../LICENSE)).
