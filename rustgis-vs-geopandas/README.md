# RustGIS face à GeoPandas : un banc d'essai sur les données réelles de Marseille

[RustGIS](https://github.com/opengeos/RustGIS) est un SIG libre écrit entièrement en Rust, publié fin 2026, qu'on peut aussi piloter depuis Python. Avant de lui confier une chaîne de production, deux questions se posent : **donne-t-il les mêmes résultats que l'outil de référence, et va-t-il plus vite ?**

Ce banc d'essai y répond sur des données réelles : la même chaîne de huit géotraitements, écrite une fois avec RustGIS et une fois avec GeoPandas (Shapely 2, GEOS), sur tout Marseille. Chaque résultat est comparé entité par entité à celui de l'autre moteur.

[**Tableau de bord**](https://freedat.github.io/MyProjects/rustgis-vs-geopandas/docs/)

## Les données

| Couche | Source | Entités |
|---|---|---|
| Bâtiments | Cadastre Etalab, seize arrondissements | 301 276 |
| Parcelles | Cadastre Etalab | 126 366 |
| Adresses | Base Adresse Nationale | 94 229 |
| Arrondissements | API Découpage administratif | 16 |

## Résultats

Mesurés sur un exécuteur GitHub Actions (4 cœurs), avec RustGIS 0.14.0 et GeoPandas 1.2.1 (GEOS 3.14.1), médiane de 3 passages. Chiffres exacts : [`outputs/resultats.json`](outputs/resultats.json).

**Les résultats concordent pour les huit opérations** : quatre sont identiques, quatre équivalentes selon des seuils fixés avant de lancer le banc.

| Opération | Verdict | GeoPandas | RustGIS, 1 cœur | RustGIS, 4 cœurs |
|---|---|---|---|---|
| Lecture des quatre couches | identique | 3,9 s | 1,2 s* | 1,2 s* |
| Surface de chaque bâtiment | équivalent | 0,5 s | 0,8 s | 0,3 s |
| Tampon de 10 m autour de chaque bâtiment | équivalent | 9,8 s | 20,2 s | 8,3 s |
| Parcelle de chaque adresse | équivalent | 0,1 s | 0,3 s | 0,6 s |
| Adresses par arrondissement | identique | 0,06 s | 0,3 s | 0,1 s |
| Fusion des parcelles par arrondissement | identique | 5,7 s | 0,4 s | 0,4 s |
| Découpe des bâtiments par le 1er arrondissement | identique | 0,9 s | 0,4 s | 0,3 s |
| Intersection bâtiments × arrondissements | équivalent | 11,9 s | 33,1 s | 12,3 s |
| **Chaîne complète** | | **32,8 s** | **56,7 s** | **23,5 s** |

\* RustGIS ouvre les grandes couches « en place » et ne charge les entités qu'au premier traitement, qui en porte le coût : sa lecture n'est pas comparable à celle de GeoPandas.

Ce que disent ces chiffres :

- **À ressources égales, GeoPandas reste plus rapide** : sur un seul cœur, RustGIS met 1,7 fois plus de temps sur la chaîne complète. L'écart vient surtout du tampon et de l'intersection, deux à trois fois plus lents.
- **RustGIS se parallélise sans rien écrire** : sur 4 cœurs, il boucle la chaîne 1,4 fois plus vite que GeoPandas, qui n'en utilise qu'un.
- **La fusion des parcelles est 14 fois plus rapide avec RustGIS**, même sur un cœur : 0,4 s contre 5,7 s. Une partie de l'écart vient de la réparation des géométries invalides, que GEOS exige (ci-dessous).

### Les écarts, un par un

- **Surface** : RustGIS mesure sur l'ellipsoïde WGS 84, GeoPandas dans une projection équivalente centrée sur Marseille. L'écart médian est de 0,00002 %, et 11 bâtiments sur 301 276 dépassent 0,1 %. La surface totale diffère de moins de 1 m² sur 26,4 millions.
- **Tampon** : RustGIS trace un quart de cercle en 32 segments, GEOS en 8 par défaut. Sur le jeu d'essai, ce seul réglage rend les tampons de GEOS 0,11 % plus petits. Avec 32 segments des deux côtés, l'écart médian tombe à 0,000004 % et le recouvrement médian (intersection sur union, sur 3 000 bâtiments) est de 0,999999.
- **Point dans polygone** : 3 adresses sur 94 229 sont rattachées différemment. Pour chacune, un moteur la met dans une parcelle et l'autre hors de toute parcelle : le point est vraisemblablement posé sur le bord de la parcelle, où les deux moteurs tranchent différemment. Les deux laissent environ 3 475 adresses hors parcelle, sur la voirie non cadastrée.
- **Géométries invalides** : le cadastre contient 5 bâtiments et 5 parcelles invalides au sens de GEOS. Sans réparation, GEOS refuse la fusion des parcelles (« TopologyException ») ; la chaîne GeoPandas les répare donc avec `make_valid`, et ce temps lui est compté. RustGIS les traite sans réparation, et sa fusion rend la même surface à 10⁻⁹ près.
- **Intersection** : 301 396 morceaux des deux côtés. 8 morceaux dépassent 0,1 % d'écart : vraisemblablement de petits éclats le long des limites d'arrondissement, là où un segment n'a pas tout à fait le même tracé en longitude/latitude (RustGIS) et dans le plan (GeoPandas).

## Limites

- Un exécuteur GitHub Actions est une machine partagée : les temps varient d'un passage à l'autre, et seul leur ordre de grandeur compte. Pour des mesures fines, il faudrait plusieurs passages sur une machine dédiée.
- Chaque moteur tourne dans un processus à lui. La mémoire maximale mesurée (5,7 Go pour GeoPandas, 14,6 Go pour RustGIS) ne compare pas les moteurs eux-mêmes : le processus RustGIS convertit aussi chaque résultat en GeoDataFrame pour la comparaison.
- La mise au point a montré que RustGIS règle la mémoire permise à un tampon sur celle qu'il occupe déjà. Dans un même processus, après un premier passage, le tampon de 301 276 bâtiments sur 4 cœurs était refusé (« memory budget exceeded », limite tombée à 512 Mio). D'où un processus par moteur.
- GeoPandas n'utilise qu'un cœur. Une version parallèle, avec dask-geopandas par exemple, changerait la comparaison sur plusieurs cœurs.
- RustGIS est jeune et change chaque semaine : la version est épinglée (0.14.0), et ces résultats ne valent que pour elle.

## Méthode

| Étape | Fichier | Détail |
|---|---|---|
| Données | `src/donnees.py` | Cadastre Etalab par arrondissement, BAN du département filtrée sur les seize arrondissements, contours de geo.api.gouv.fr. Un identifiant stable pour chaque entité : les bâtiments du cadastre n'en ont pas, ils reçoivent code d'arrondissement et rang. |
| Deux moteurs | `src/moteurs.py` | La même interface de huit opérations. RustGIS par son paquet Python (`calculateGeometry`, `buffer`, `spatialJoin`, `countPoints`, `dissolve`, `clip`, `intersect`), GeoPandas par `area`, `buffer`, `sjoin`, `dissolve`, `clip`, `overlay`. |
| Chronométrage | `src/banc.py` | Trois passages par opération, médiane retenue. Un processus par moteur : GeoPandas, RustGIS sur 1 cœur, RustGIS sur tous les cœurs. La conversion des résultats pour la comparaison est hors chronomètre. |
| Comparaison | `src/comparer.py` | Appariement par identifiant. Écarts relatifs de surface (médiane, 99e centile, maximum), part d'adresses dans la même parcelle, comptages, recouvrement géométrique sur un échantillon déterministe d'environ 1 % des entités. Seuils écrits à l'avance. |
| Qualité | `tests/` | 9 tests sur un jeu fictif construit au mètre près : aucune opération en écart, surfaces à 10⁻⁶, tampons identiques avec 32 segments, bâtiments à cheval sur deux arrondissements, détection d'un désaccord de jointure. |

Tout tourne dans GitHub Actions, du téléchargement des données à la publication, en une vingtaine de minutes.

`RustGIS` `GeoPandas` `Shapely` `GEOS` `Cadastre Etalab` `BAN` `Benchmark`

---
© 2025-2026 Linda Ben Rais. Tous droits réservés : consultation libre, aucune réutilisation sans accord écrit (voir [LICENSE](../LICENSE)).
