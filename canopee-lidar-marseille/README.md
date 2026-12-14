# Ombre et chaleur à Marseille, carreau par carreau

Où manque-t-on d'arbres à Marseille, qui en manque, et où planter d'abord ? Ce projet mesure **chaque mètre carré de la ville avec le LiDAR HD de l'IGN (213 millions de pixels)**, sépare arbres, bâtiments et sol libre, puis croise ces mesures avec les **carreaux de 200 m de l'Insee** (habitants, âges, revenus) et la température de surface l'été vue par Landsat.

**[Tableau de bord](https://freedat.github.io/MyProjects/canopee-lidar-marseille/docs/)**

## Résultats

### Contrôles : deux sources indépendantes confirment le LiDAR

| Contrôle | |
|---|---:|
| Carreaux habités des seize arrondissements, tous couverts | 3 166 (772 600 habitants) |
| Tuiles LiDAR d'un kilomètre lues, en échec | 213, 0 |
| Bâtiments comparés à la BD TOPO | 186 507 |
| Hauteur LiDAR contre hauteur BD TOPO : corrélation | **0,93** |
| Écart médian de hauteur, part des bâtiments à moins de 3 m | 0,8 m, 94 % |
| Canopée LiDAR contre indice de végétation Landsat (Spearman) | **0,83** |

### L'ombre est inégalement répartie

- Les arbres de plus de 3 m couvrent **26 % du sol** des quartiers habités, de 12 % dans le 2e arrondissement à 33 % dans le 11e.
- Chaque décile regroupe un dixième des habitants, classés selon le niveau de vie de leur carreau. Les 10 % les plus modestes disposent de **13 m² d'arbres par habitant, les 10 % les plus aisés de 126 m²**. L'écart de canopée est plus faible (20 % contre 30 %) : c'est surtout la densité qui joue, un quartier peuplé partage ses arbres entre plus d'habitants.
- La température de surface suit : **+3,5 °C** au-dessus de la médiane pour le premier décile, +0,3 °C pour le dernier.

### Plus d'arbres, des sols moins chauds

| Modèle de la température de surface (2 660 carreaux) | Effet de +10 points de canopée | Intervalle à 95 % | R² |
|---|---:|---:|---:|
| Canopée seule | −0,97 °C | −1,14 à −0,81 | 0,26 |
| Avec forme urbaine et relief | −1,00 °C | −1,13 à −0,87 | 0,50 |
| **Avec l'arrondissement en plus** | **−0,68 °C** | −0,80 à −0,57 | 0,71 |

Les parts du sol (arbres, bâti, végétation basse, sol libre) font 100 % : le sol libre sert de référence. Le coefficient se lit donc comme 10 points de sol libre remplacés par des arbres, le cas d'une plantation. Une première version prenait la végétation basse pour référence : l'effet de la canopée y semblait nul, parce que la végétation basse rafraîchit presque autant vue du satellite (−0,83 °C). Le choix de la référence change la question posée, pas les données. L'altitude (−1,8 °C par 100 m) et l'éloignement de la mer comptent autant que la végétation.

Validation hors échantillon, par blocs d'un kilomètre (le modèle prévoit des quartiers entiers qu'il n'a jamais vus) : il explique **49 %** des écarts de température, contre 29 % sans la canopée.

### Où planter : cibler double le bénéfice

L'indice de priorité combine la chaleur (35 %), le manque d'ombre (20 %), les enfants de moins de 6 ans et personnes de 65 ans et plus par hectare (30 %) et la part de ménages pauvres (15 %). Les poids se règlent dans le tableau de bord. Pour 20 000 arbres de 40 m² de couronne, en plantant au plus 10 % du sol libre de chaque carreau :

| Où planter les mêmes arbres | Carreaux | Personnes fragiles concernées | Gain pour elles (base 100) |
|---|---:|---:|---:|
| **Indice de priorité** | 514 | **80 000** | **100** |
| Les carreaux les plus chauds | 442 | 32 600 | 46 |
| Au hasard | 547 | 40 400 | 48 |
| Là où il y a le plus de place | 331 | 16 800 | 35 |

Planter là où il fait le plus chaud ne suffit pas : les carreaux les plus chauds sont souvent peu habités (zones d'activité). L'indice place les arbres là où chaleur et habitants fragiles se cumulent, et **double le bénéfice** pour eux.

Le plan ne tient pas à mes poids : sur 300 jeux de poids tirés au hasard, **79 % des carreaux du plan restent dans le plan** en médiane, et le gain pour les personnes fragiles reste à 93 % de celui du plan par défaut.

### Six tissus urbains

Une typologie par k-moyennes (forme du bâti, âge des logements, densité) décrit la ville : centre dense et faubourgs (254 000 habitants, 49 % du sol bâti, 11 m² d'arbres par habitant, +2,8 °C), grands ensembles et résidences de 1946 à 1990 (280 000 habitants), quartiers récents, noyaux villageois, collines et pavillons arborés (364 m² d'arbres par habitant, +0,6 °C), espaces ouverts. Les groupes décrivent des formes de ville et leurs ressources, pas des populations.

## Limites

- Landsat mesure la température du sol et des toits à 30 m, pas celle de l'air ni l'ombre portée sur les passants : le bénéfice réel d'un arbre de rue est sous-estimé pour le piéton, et mal mesuré pour le sol.
- Le lien canopée-chaleur est une comparaison entre carreaux, pas une expérience. Le gain du plan est un ordre de grandeur, qui suppose que des arbres plantés auront, adultes, l'effet moyen des arbres existants.
- Le « sol libre » comprend la voirie : la part réellement plantable est une hypothèse réglable.
- 665 carreaux de moins de 11 ménages ont des données Insee estimées. 506 carreaux sans température Landsat (0,5 % des habitants) sont hors du modèle et du plan.

## Méthode

| Étape | Fichier | Détail |
|---|---|---|
| Données | `src/donnees.py` | Filosofi 2021 (carreaux des seize arrondissements). Modèle numérique de hauteur du LiDAR HD lu par tuiles d'un kilomètre au pas d'un mètre (service WMS de la Géoplateforme), bâtiments de la BD TOPO (WFS) rastérisés au même pas. Chaque tuile est réduite aussitôt à des sommes par carreau, mises en cache : les 850 Mo de rasters ne sont jamais stockés. |
| Classes de sol | `src/donnees.py` | Bâti si le pixel tombe dans une emprise ; hors bâti, arbre au-dessus de 3 m, végétation basse ou objet entre 0,5 et 3 m, sol libre en dessous. Rattachement au carreau par projection Lambert-93 vers LAEA. |
| Indicateurs et modèle | `src/canopee.py` | Canopée, emprise, hauteur du bâti, m² d'arbres par habitant. Moindres carrés avec effets fixes d'arrondissement, erreurs types groupées par carré d'un kilomètre (les carreaux voisins se ressemblent). |
| Plan et typologie | `src/canopee.py` | Indice en rangs centiles, allocation gloutonne sous capacité, quatre stratégies comparées. K-moyennes sur neuf variables centrées réduites, groupes nommés par le profil type le plus proche. |
| Qualité | `tests/` | 10 tests : rastérisation et cours intérieures, classes de pixels, grille Insee, couverture des tuiles, hauteur par bâtiment, capacité et ordre du plan, indice, sensibilité aux poids, déciles, JSON. |

La température vient du projet [îlots de chaleur](../ilots-de-chaleur-marseille), calculée sur la même grille. Tout tourne dans GitHub Actions en une demi-heure.

`LiDAR HD` `BD TOPO` `Filosofi` `Landsat` `statsmodels` `scikit-learn` `MapLibre`

---
© 2025-2026 Linda Ben Rais. Tous droits réservés : consultation libre, aucune réutilisation sans accord écrit (voir [LICENSE](../LICENSE)).
