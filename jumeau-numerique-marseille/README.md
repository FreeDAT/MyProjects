# Jumeau numérique de Marseille : la ville entière, bâtiment par bâtiment

Les 240 km² de la commune sont reconstruits à partir du **LiDAR HD de l'IGN** : 330 tuiles d'un kilomètre, 330 millions de pixels d'un mètre. Ils sont ensuite superposés à neuf autres sources : BD TOPO, orthophoto infrarouge, carreaux de 200 m de l'Insee, Landsat, PVGIS, horaires de la RTM, répertoire Sirene, OpenStreetMap et jumeau des crues de l'Huveaune.

Chaque superposition crée une donnée qu'aucune source ne contient seule :
- les habitants de chaque bâtiment ;
- le soleil reçu par chaque toit ;
- les arbres visibles depuis chaque logement ;
- l'occupation du sol au mètre ;
- les emplois accessibles depuis chaque quartier.

Le [jumeau du 3e arrondissement](../jumeau-soleil-chaleur-marseille) reste le zoom détaillé : calcul heure par heure, ombres dans les rues. Il sert ici de référence de validation.

**[Tableau de bord 3D](https://freedat.github.io/MyProjects/jumeau-numerique-marseille/docs/)** : 259 226 bâtiments en 3D (tuiles vectorielles PMTiles), carreaux en colonnes, carte à deux variables, simulateur solaire.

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

- 144 398 toits reçoivent au moins 1 100 kWh/m² par an sur 20 m² ou plus. Ils pourraient porter 2,6 GWc et produire **3,3 TWh par an**, soit 4 200 kWh par habitant. C'est un plafond technique : toits supposés plats, sans obstacles, sans état des charpentes.
- Le potentiel est concentré : **1 % des toits portent 20 % de la production**, et 13 836 toits en portent la moitié. Les toits résidentiels pèsent 1,6 TWh, les commerces et services 0,7 TWh.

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

## Limites

- **Habitants par bâtiment** : estimés en répartissant les carreaux Insee au prorata des logements (BD TOPO) ou du volume. Ce n'est pas un recensement.
- **Température** : de surface (Landsat, 30 m), pas de l'air, sur des étés sans nuages.
- **Emplois** : connus par tranche d'effectifs, d'où une fourchette ; le Sirene localise le siège de l'établissement.
- **Accessibilité** : horaires théoriques, marche à vol d'oiseau.
- **Soleil** : toits traités comme horizontaux.
- **Crue** : seule l'Huveaune est modélisée ; 23 600 habitants dans 5 494 bâtiments atteints par 20 cm d'eau lors de la crue de référence (350 m³/s à Aubagne).
- **Espaces verts** : OpenStreetMap, couverture du sol seulement. Les périmètres réglementaires sont exclus, car celui du parc des Calanques couvre surtout la mer. La distance est mesurée à vol d'oiseau.
- **Orthophoto** : non redressée objet par objet, d'où une tolérance de 2 m pour la végétation des objets hauts.

## Méthode

| Étape | Code | Contenu |
|---|---|---|
| Données | `src/donnees.py` | Téléchargement des sources : 330 tuiles LiDAR (modèles numériques de hauteur et de surface), emprises BD TOPO, indice de végétation de l'orthophoto infrarouge, carreaux Insee, relief à 50 m, PVGIS, Landsat, GTFS RTM, Sirene (DuckDB), OpenStreetMap (Overpass, sinon l'extrait Geofabrik lu par pyosmium) |
| Bâtiments | `src/batiments.py` | Par tuile : hauteur et toit de chaque bâtiment ; horizon à 1 m dans 72 directions et horizon des collines jusqu'à 15 km (Numba) ; soleil de l'année type ; masque de végétation régularisé par Ising ; houppiers ; six classes d'occupation du sol par carreau |
| Jumeau | `src/jumeau.py` | Habitants par bâtiment, règle 3-30-300, température, accessibilité (Connection Scan Algorithm en Numba), crue, modèle autologistique, indicateurs efficients, tuiles vectorielles (tippecanoe) |
| Carte | `docs/index.html` | MapLibre GL JS (bâtiments extrudés, PMTiles lus par requêtes partielles), deck.gl (carreaux) |

L'intégration continue (`.github/workflows/jumeau-numerique-marseille.yml`) enchaîne trois jobs avec cache : sources, LiDAR, puis calcul et publication.

Les 28 tests tournent sur un monde synthétique (`tests/faux.py`). Ils couvrent notamment :
- l'exactitude de la coupe minimale contre l'énumération des 512 cartes d'une grille 3 × 3 ;
- le débruitage par le modèle d'Ising ;
- les paramètres retrouvés par le modèle autologistique sur données simulées ;
- les classes d'occupation du sol ;
- le soleil, l'accessibilité et la répartition des habitants.

```
pip install -r requirements.txt
python src/donnees.py sources && python src/donnees.py tuiles
python src/batiments.py && python src/jumeau.py
pytest tests
```
