# Jumeau numérique de Marseille : la ville entière, bâtiment par bâtiment

Les 240 km² de la commune sont reconstruits à partir du **LiDAR HD de l'IGN** : 330 tuiles d'un kilomètre, 330 millions de pixels d'un mètre. Ils sont ensuite superposés à neuf autres sources : BD TOPO, orthophoto infrarouge, carreaux de 200 m de l'Insee, Landsat, PVGIS, horaires de la RTM, répertoire Sirene, OpenStreetMap et jumeau des crues de l'Huveaune.

Chaque superposition crée une donnée qu'aucune source ne contient seule :
- les habitants de chaque bâtiment ;
- le soleil reçu par chaque toit ;
- les arbres visibles depuis chaque logement ;
- l'occupation du sol au mètre ;
- les emplois accessibles depuis chaque quartier.

Le [jumeau du 3e arrondissement](../jumeau-soleil-chaleur-marseille) reste le zoom détaillé : calcul heure par heure, ombres dans les rues. Il sert ici de référence de validation.

> **In English.** The 240 km² of Marseille rebuilt from 330 IGN LiDAR HD tiles and combined with nine other sources to create data no single source holds: residents per building, solar energy per roof, trees visible from each home, land cover at one metre. 259,226 buildings in 3D in the browser, each derived dataset validated against an independent source (building heights r = 0.94), and two Ising models (vegetation mask by graph cut, autologistic model of hot spots).

**[Tableau de bord 3D](https://freedat.github.io/MyProjects/jumeau-numerique-marseille/docs/)** : 259 226 bâtiments en 3D (tuiles vectorielles PMTiles), carreaux en colonnes, carte à deux variables, simulateur solaire.

**[Volet territoires](https://freedat.github.io/MyProjects/jumeau-numerique-marseille/docs/territoires.html)** : débroussaillement obligatoire lu dans le nuage de points, parkings et loi APER, toits inclinés, ombre des rues, ruissellement, artificialisation, et un plan d'actions par carreau.

## Résultats

### Contrôles : chaque donnée créée est confrontée à une source indépendante

| Donnée créée | Source de contrôle | Résultat |
|---|---|---:|
| Hauteur des bâtiments (LiDAR) | Hauteur de la BD TOPO, 179 936 bâtiments | r = 0,94 ; écart médian 0,8 m |
| Soleil par toit (calcul ville) | Jumeau détaillé du 3e, 3 454 toits | r = 0,98 ; écart médian +1,6 % ; production 100,5 % |
| Soleil des toits dégagés | PVGIS, plan horizontal | 1 667 contre 1 689 kWh/m² (−1,3 %) |
| Logements par carreau (BD TOPO) | Ménages de l'Insee, 2 482 carreaux | r = 0,80 ; 353 818 contre 356 128 |
| Habitants répartis entre bâtiments | Total Insee | 99,98 % répartis |
| Masque de végétation | Toits et arbres de référence, tuiles de test | justesse 94,1 % |

### Les arbres : un accès très inégal, une règle presque jamais remplie

- La canopée couvre **16,5 % de la commune** et 22,9 % des carreaux habités. Le LiDAR et l'orthophoto infrarouge détectent 846 783 houppiers, dont 725 661 de 5 m et plus.
- Sans l'infrarouge, la canopée des carreaux habités serait comptée à 26,0 % : 15 % des pixels hauts hors bâti ne sont pas végétaux (véhicules, mâts, grues, murs).
- **Règle 3-30-300** (Konijnendijk) : 82 % des habitants ont 3 arbres établis à moins de 25 m, 45 % un espace vert à moins de 300 m, mais seulement 11 % vivent dans un voisinage à 30 % de canopée. **7,8 % remplissent les trois critères.** Pour comparaison, une évaluation de 894 villes européennes trouve 1,7 %.
- Du dixième des habitants au niveau de vie le plus faible au dixième le plus aisé, la surface d'arbres par habitant passe de **10 à 118 m²** et la température de surface de **+1,3 à −1,8 °C** autour de la médiane.

### Ce que l'écart ne dit pas : les quartiers modestes ont d'autres ressources

| Dixième de niveau de vie | 1er | 5e | 10e |
|---|---:|---:|---:|
| Arbres par habitant | 10 m² | 21 m² | 118 m² |
| Habitants à moins de 300 m d'un espace vert | 58 % | 43 % | 51 % |
| Emplois accessibles en 45 min de transports | 321 000 | 333 000 | 264 000 |

Les quartiers les plus modestes sont les plus denses et les mieux desservis. Ils sont plus proches des parcs publics et des emplois en transports en commun, et moins dotés en arbres et en fraîcheur. Ces écarts décrivent des ressources des lieux, pas des populations.

### Le soleil des toits : un plafond technique concentré sur peu de toits

- 140 164 toits reçoivent au moins 1 100 kWh/m² par an, sur le plan de leurs pans, sur 20 m² ou plus. Ils pourraient porter 2,7 GWc et produire **3,3 TWh par an**, soit 4 300 kWh par habitant. C'est un plafond technique : sans obstacles sur les toits ni état des charpentes.
- Le potentiel est concentré : **1 % des toits portent 19 % de la production**, et 13 580 toits en portent la moitié. Les toits résidentiels pèsent 1,6 TWh, les commerces et services 0,7 TWh.

### Emplois et transports

- 23 794 établissements employeurs actifs (Sirene), entre 260 000 et 516 000 emplois selon les tranches d'effectifs (milieu : 388 000).
- Depuis le carreau médian, 84 % des emplois de la ville sont à moins de 45 minutes en transports en commun (départ 7 h 30 à 8 h 20 un mardi). Pour le dixième le moins bien desservi, c'est 53 %. Les 11e et 16e arrondissements sont les plus éloignés (205 000 et 174 000 emplois).

### Modèle d'Ising (1) : un masque de végétation sans bruit

Pixel par pixel, le seuil sur l'indice de végétation laisse des taches isolées et des bords de houppiers déchiquetés. Le masque est régularisé par un **modèle d'Ising** :
- chaque pixel reçoit la cote « végétal contre non végétal » que lui donne l'infrarouge (régression logistique) ;
- chaque paire de voisins de classes différentes coûte β ;
- la carte la plus probable est obtenue exactement par coupe minimale de graphe (PyMaxflow).

β est choisi sur 22 tuiles de réglage. Il est évalué sur 22 autres tuiles, et la cote est calée sur 22 tuiles encore différentes.

| Tuiles de test | Seuil seul | Ising, β = 1 |
|---|---:|---:|
| Justesse équilibrée | 93,9 % | **94,1 %** |
| Arbres classés végétaux | 90,3 % | 90,7 % |
| Toits classés non végétaux | 97,5 % | 97,5 % |
| Végétation en taches de moins de 5 m² | 0,048 % | 0,001 % |

Le gain de justesse est modeste. Le bruit, lui, disparaît presque entièrement, sans perte sur les toits.

### Modèle d'Ising (2) : pourquoi les carreaux chauds se regroupent

On cherche quels carreaux font partie des 20 % les plus chauds en surface l'été (au moins 1,6 °C au-dessus de la médiane). Une régression logistique ordinaire laisse des résidus regroupés dans l'espace (indice de Moran 0,37, p = 0,001) : ses intervalles de confiance supposent à tort des carreaux indépendants.

Le **modèle autologistique centré** (Caragea et Kaiser, 2009) est un modèle d'Ising dont le champ extérieur dépend des variables. Il est estimé par pseudo-vraisemblance, avec des intervalles obtenus par bootstrap paramétrique (200 tirages de Gibbs).

| Effet pour un écart-type, à la place du sol minéral | Logistique ordinaire | Autologistique |
|---|---:|---:|
| Canopée (+13 points) | −1,43 [−1,59 ; −1,27] | **−1,75 [−2,02 ; −1,56]** |
| Herbe et végétation basse (+13 points) | −0,08 [−0,20 ; 0,05] | −0,03 [−0,18 ; 0,14] |
| Emprise bâtie (+14 points) | −0,09 [−0,22 ; 0,03] | −0,20 [−0,42 ; 0,00] |
| Hauteur du bâti (+4,4 m) | −0,16 [−0,27 ; −0,04] | −0,23 [−0,42 ; −0,04] |
| Altitude (+57 m) | −0,30 [−0,42 ; −0,17] | −0,11 [−0,25 ; 0,05] |
| Dépendance entre voisins η | – | 0,97 [0,92 ; 1,04] |

- Quand on remplace du sol minéral par de la canopée, la cote d'être un carreau chaud baisse fortement. L'herbe ne fait pas cet effet en été : sèche, elle chauffe presque autant que le sol.
- Une fois le regroupement spatial modélisé, l'effet apparent de l'altitude se réduit de deux tiers : il captait en partie la géographie des quartiers.
- Ce sont des associations entre lieux, pas des effets causaux.

### Des indicateurs efficients

16 indicateurs sont calculés par carreau habité. Une sélection gloutonne de sous-ensemble de colonnes retient, un par un, ceux qui reconstruisent le mieux tous les autres. **10 indicateurs en reconstruisent 82 %.** Les premiers sont les arbres par habitant, la végétation toutes strates, la part de propriétaires, puis les habitants accessibles en 45 minutes.

## Volet territoires : cinq usages du LiDAR pour la commune

**[Tableau de bord du volet](https://freedat.github.io/MyProjects/jumeau-numerique-marseille/docs/territoires.html)** · code : `src/nuages.py`, `src/territoires.py`

Chaque volet répond à une obligation légale ou à un risque que la commune doit gérer, avec ce qu'une photographie aérienne ne voit pas : la hauteur, et ce qui est sous les arbres.

### 1. Débroussaillement obligatoire, lu dans le nuage de points

Dans les Bouches-du-Rhône, l'arrêté préfectoral du 15 octobre 2025 impose de débroussailler 50 m autour des constructions situées dans les massifs ou à moins de 200 m. Le contrôle revient au maire. Le modèle de hauteur ne voit que le dessus des arbres. Le nuage de points LiDAR HD classé, lui, garde les échos qui traversent le feuillage.

- 167 dalles d'un kilomètre (vols de fin juillet et début août 2025) ont été téléchargées, réduites à des grilles de comptage au mètre, puis effacées.
- Le traitement porte sur 44 766 constructions du zonage informatif de l'IGN (61 000 habitants estimés), soit 3 462 ha de bande de 50 m. Les pentes de plus de 40° sont exclues, comme le prévoit l'arrêté.
- **43 % de la bande porte de la végétation que l'arrêté demande de supprimer.**

| Motif (article 3.1 de l'arrêté) | Surface |
|---|---:|
| Houppiers non séparés de 3 m (c1) | 1 124 ha |
| Broussailles et branches basses sous les arbres (b1, c1) | 482 ha |
| Broussailles à moins de 3 m d'un bâtiment ou d'un houppier (b2) | 320 ha |
| Houppiers à moins de 3 m d'un bâtiment (c1) | 76 ha |

- 7 338 toits sont surplombés par des branches.
- Les grands arbres de plus de 15 m sans végétation dessous sont exemptés de la règle d'écartement, comme le prévoit l'arrêté.
- **Contrôle :** 94 % des houppiers du modèle de hauteur sont retrouvés dans le nuage de points, et 87 % de la végétation haute du nuage dans le modèle de hauteur.
- **Ce que le résultat n'est pas :** un outil de ciblage des contrôles, pas une preuve d'infraction. La végétation a pu être coupée depuis le vol, et le constat reste fait sur place par un agent assermenté.
- **Publication :** aucun avis n'est publié maison par maison. Les résultats sont agrégés par carreau de 200 m.

### 2. Parkings de surface et loi APER

La loi APER impose des ombrières solaires sur la moitié des parkings extérieurs de plus de 1 500 m² ; un parking ombragé par des arbres sur au moins la moitié de sa surface en est exempté.

| Parkings de surface (OpenStreetMap) | |
|---|---:|
| Parkings | 1 882 (201 ha) |
| Plus de 10 000 m² | 10 (32 ha) |
| 1 500 à 10 000 m² | 293 (88 ha) |
| Exemptés par leurs arbres | 6 |
| Ombrières obligatoires | 59 ha, **106 MWc, 126 GWh par an** |

- **Soleil :** il est calculé à 3 m de haut, à la hauteur d'une ombrière, avec les ombres des bâtiments, des arbres et des collines. Médiane : 1 528 kWh/m² par an.
- **Contrôle de la géométrie :** les places estimées à 25 m² par place correspondent à la capacité déclarée dans OpenStreetMap. Corrélation de 0,94 sur 109 parkings, rapport médian de 0,94.
- **Véhicules :** les modèles de surface de l'IGN excluent les échos non classés, donc les véhicules. Ils sont comptés dans le nuage de points là où il a été lu, soit 766 parkings et 7 000 véhicules. L'occupation médiane est de 24 % des places estimées le jour du vol, en plein été.

### 3. Toits inclinés

- 68 % des surfaces de toit sont des pans en pente (23° en médiane).
- La pente et l'orientation sont lues au mètre. Le soleil direct est pondéré par l'angle d'incidence sur le pan, et le ciel diffus par la part de ciel que voit le pan.
- Suivre la pente réelle change la production possible de +2 % (3,31 TWh contre 3,24). Les pans nord perdent leur surface favorable, les pans sud en gagnent.
- **Contrôle contre PVGIS** sur les pans dégagés de 25 à 35° : −5,8 % au sud, −3,2 % à l'est, −4,6 % à l'ouest. Les toits plats, eux, ne s'écartaient que de −1,3 %. La sous-estimation vient du ciel diffus, compté égal dans toutes les directions, et de la lumière renvoyée par le sol, ignorée.

### 4. Ombre des rues un jour de juillet

L'ombre est calculée le 21 juillet, heure par heure de 10 h à 19 h, à 1,5 m du sol, sur les 32 km² de rues, places et cours à découvert des carreaux habités. Elle est calculée deux fois, avec et sans les arbres.

- **5,6 % des rues sont à l'ombre à 15 h**, soit 11 % pour l'habitant moyen. Elles reçoivent 1,1 h d'ombre par jour sur 9 heures.
- **Les arbres ne donnent que 12 % de cette ombre** : à 15 h, le soleil est haut et ce sont les bâtiments qui ombragent.
- 479 000 habitants vivent dans un carreau où moins de 10 % des rues sont à l'ombre à 15 h.
- Les quartiers les plus modestes ont plus de rues à l'ombre à 15 h (12,7 % pour le premier dixième de niveau de vie, 6,8 % pour le dernier). Leurs rues sont étroites et bordées d'immeubles. Les arbres y sont plus rares, mais pas l'ombre des façades.
- Si l'on compte aussi le sol sous les arbres (45 % du sol extérieur, jardins compris), 48 % est à l'ombre.

### 5. Ruissellement et artificialisation

Le relief du sol est tiré du LiDAR (modèle de surface moins hauteurs) au pas de 5 m, sur 26 millions de cellules. Les bâtiments sont rehaussés de 20 m pour que l'eau d'un orage suive les rues. Les dépressions sont comblées par inondation prioritaire (Barnes et al., 2014), puis l'eau suit la plus forte pente (D8).

- 9 153 bâtiments (21 300 habitants) touchent un axe d'écoulement drainant au moins 10 ha.
- 1 249 cuvettes du relief naturel, d'au moins 30 cm de profondeur et 500 m², couvrent 570 ha. Elles contiennent 4 179 bâtiments (13 100 habitants).
- **Contrôle contre les 395 km de cours d'eau à l'air libre de la BD TOPO** :

| Axes drainant au moins | Longueur calculée | Cours d'eau retrouvés à 25 m | Axes sur un cours d'eau |
|---|---:|---:|---:|
| 2 ha | 1 536 km | 45 % | 13 % |
| 20 ha | 517 km | 26 % | 21 % |
| 100 ha | 215 km | 11 % | 21 % |

L'accord est moyen, et c'est un résultat en soi. En ville, beaucoup de cours d'eau de la BD TOPO suivent d'anciens lits aujourd'hui couverts ou détournés par la voirie. Dans les massifs, les ravins cartographiés sont souvent plus petits que les seuils. C'est un indicateur topographique, pas une simulation hydraulique : ni réseau d'égout, ni pluie.

**Artificialisation** (occupation du sol annuelle à 10 m tirée de Sentinel-2, 2017 à 2023) :
- 65 ha sont devenus bâtis deux années de suite, mais 51 ha ont « disparu » : c'est le bruit de la classification.
- Le Cerema mesure 102 ha d'espaces naturels, agricoles et forestiers consommés sur la même période, par les fichiers fonciers.
- La corrélation avec le bâti du LiDAR n'est que de 0,38 par carreau.

À 10 m, l'imagerie satellite ne suffit pas à suivre le « zéro artificialisation nette » d'une ville dense. Une seconde campagne LiDAR le permettra.

### Plan d'actions par carreau

Quatre leviers sont calculés pour chaque carreau habité. Chacun croise un besoin et la population qui le subit.

| Levier | Besoin | Population concernée |
|---|---|---|
| Ombre | chaleur, rues sans ombre | enfants et personnes âgées |
| Parkings | surface obligée par la loi APER, chaleur | – |
| Eau | axes d'écoulement et cuvettes, sols imperméables | habitants exposés |
| Feu | végétation à supprimer | habitants concernés |

La priorité d'un carreau est la moyenne des rangs. 2 000 pondérations sont tirées au hasard (loi de Dirichlet) pour tester si le classement dépend du choix des poids.
- Seuls 15 carreaux restent dans les 10 % prioritaires pour au moins 80 % des pondérations.
- Sur les 317 carreaux du premier décile, 60 % y restent pour la moitié des pondérations.
- Le levier dominant de ces carreaux est le feu (192), devant les parkings (90) et l'eau (34).
- **Conclusion :** le choix des poids est politique, et le tableau de bord le montre plutôt que de le cacher.

## Limites

- **Habitants par bâtiment** : estimés en répartissant les carreaux Insee au prorata des logements (BD TOPO) ou du volume. Ce n'est pas un recensement.
- **Température** : de surface (Landsat, 30 m), pas de l'air, sur des étés sans nuages.
- **Emplois** : connus par tranche d'effectifs, d'où une fourchette ; le Sirene localise le siège de l'établissement.
- **Accessibilité** : horaires théoriques, marche à vol d'oiseau.
- **Soleil** : les pans de toit suivent leur pente réelle ; ciel diffus isotrope, sans lumière renvoyée par le sol (−3 à −6 % face à PVGIS sur les pans inclinés).
- **Nuages de points** : vols de l'été 2025 ; la végétation et les véhicules ont pu changer depuis.
- **Crue** : seule l'Huveaune est modélisée ; 23 600 habitants dans 5 494 bâtiments atteints par 20 cm d'eau lors de la crue de référence (350 m³/s à Aubagne).
- **Espaces verts** : OpenStreetMap, couverture du sol seulement. Les périmètres réglementaires sont exclus, car celui du parc des Calanques couvre surtout la mer. La distance est mesurée à vol d'oiseau.
- **Orthophoto** : non redressée objet par objet, d'où une tolérance de 2 m pour la végétation des objets hauts.

## Méthode

| Étape | Code | Contenu |
|---|---|---|
| Données | `src/donnees.py` | Téléchargement des sources : 330 tuiles LiDAR (modèles numériques de hauteur et de surface), emprises BD TOPO, indice de végétation de l'orthophoto infrarouge, carreaux Insee, relief à 50 m, PVGIS, Landsat, GTFS RTM, Sirene (DuckDB), OpenStreetMap (Overpass, sinon l'extrait Geofabrik lu par pyosmium) |
| Bâtiments | `src/batiments.py` | Par tuile : hauteur et toit de chaque bâtiment ; horizon à 1 m dans 72 directions et horizon des collines jusqu'à 15 km (Numba) ; soleil de l'année type ; masque de végétation régularisé par Ising ; houppiers ; six classes d'occupation du sol par carreau |
| Jumeau | `src/jumeau.py` | Habitants par bâtiment, règle 3-30-300, température, accessibilité (Connection Scan Algorithm en Numba), crue, modèle autologistique, indicateurs efficients, tuiles vectorielles (tippecanoe) |
| Nuages | `src/nuages.py` | Dalles LiDAR HD classées (.copc.laz) du zonage des obligations de débroussaillement, réduites au mètre : échos au sol, végétation de 0,5 à 2 m, de 2 à 3 m, au-dessus de 3 m, végétation au-dessus des toits, échos non classés de 1 à 2,8 m (véhicules) |
| Territoires | `src/territoires.py` | Débroussaillement, parkings et loi APER, toits inclinés, ombre des rues, ruissellement (inondation prioritaire, D8, en Numba), artificialisation, plan d'actions, tuiles vectorielles du volet |
| Carte | `docs/index.html`, `docs/territoires.html` | MapLibre GL JS (bâtiments extrudés, PMTiles lus par requêtes partielles), deck.gl (carreaux) |

L'intégration continue (`.github/workflows/jumeau-numerique-marseille.yml`) enchaîne quatre jobs avec cache : sources, LiDAR, nuages de points, puis calcul et publication.

Les 35 tests tournent sur un monde synthétique (`tests/faux.py`). Ils couvrent notamment :
- l'exactitude de la coupe minimale contre l'énumération des 512 cartes d'une grille 3 × 3 ;
- le débruitage par le modèle d'Ising ;
- les paramètres retrouvés par le modèle autologistique sur données simulées ;
- les classes d'occupation du sol ;
- le soleil sur un toit à deux pans, l'ombre au sol, le comptage des véhicules ;
- le comblement des dépressions, l'écoulement et le plan d'actions ;
- le soleil, l'accessibilité et la répartition des habitants.

```
pip install -r requirements.txt
python src/donnees.py sources && python src/donnees.py tuiles
python src/nuages.py && python src/batiments.py && python src/jumeau.py && python src/territoires.py
pytest tests
```

---
© 2025-2026 Linda Ben Rais. Tous droits réservés : consultation libre, aucune réutilisation sans accord écrit (voir [LICENSE](../LICENSE)).
