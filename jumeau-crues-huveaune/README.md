# Jumeau numérique des crues de l'Huveaune

L'Huveaune traverse Roquevaire, Aubagne, La Penne-sur-Huveaune et l'est de Marseille avant de rejoindre la mer au Prado. Ce jumeau reconstruit sa vallée **à 3 m de résolution à partir du LiDAR HD de l'IGN (9,6 millions de cellules sur 29 km de rivière)**, la relie aux débits mesurés en continu par Hub'Eau à Roquevaire, Aubagne et Marseille, et traduit un débit en rues inondées, bâtiments et habitants touchés. La carte 3D affiche l'état du moment, lu en direct, ou celui d'une crue de référence.

**[Tableau de bord 3D](https://freedat.github.io/MyProjects/jumeau-crues-huveaune/docs/)**

## Résultats

### Validation : le jumeau retrouve les cotes officielles de la crue centennale

La DDTM des Bouches-du-Rhône publie, pour le plan de prévention du risque d'inondation (PPRI), la cote atteinte par l'eau lors de la crue centennale de référence. Le jumeau reçoit les débits de cette crue retenus pour la cartographie du TRI Marseille-Aubagne (297 m³/s en amont de Roquevaire, 374 m³/s à l'entrée de Marseille, 460 m³/s avant la mer) ; seule la rugosité du lit majeur est calée.

| Comparaison aux cotes de la crue centennale (589 points à moins de 300 m du lit) | |
|---|---:|
| Rugosité du lit majeur qui reproduit ces cotes (Manning) | 0,12 |
| Écart absolu médian | **76 cm** |
| Points à moins de 50 cm / à moins de 1 m | 32 % / 63 % |
| Points situés dans la zone inondée simulée | **71 %** |
| Sans aucun calage (rugosité usuelle de 0,05) | eau trop basse de 53 cm en médiane, 53 % des points dans la zone |

Une rugosité de 0,12 est élevée pour un cours d'eau, mais habituelle pour un lit majeur urbain : les bâtiments freinent l'écoulement, alors que le terrain LiDAR les efface.

### Ce que toucherait chaque crue de référence

| Crue de l'étude de référence | Débit à Aubagne | Bâtiments avec 20 cm d'eau | Habitants de ces bâtiments | Surface inondée |
|---|---:|---:|---:|---:|
| Fréquente | 131 m³/s | 3 066 | 10 600 | 6,1 km² |
| Centennale | 350 m³/s | **8 676** | **31 300** | 11,0 km² |
| Extrême | 627 m³/s | 11 651 | 39 400 | 13,9 km² |

Ordre de grandeur de contrôle : la cartographie officielle du TRI compte 9 000, 31 300 et 46 700 habitants en zone inondable pour ces trois crues, mais elle inclut aussi le Jarret et les Aygalades et compte toute personne en zone inondable, quelle que soit la hauteur d'eau. Les deux mesures ne portent donc pas exactement sur le même périmètre.

### Les mesures ne contiennent aucune grande crue

- Le débit maximal mesuré à Aubagne depuis 1997 est de **64 m³/s (14 décembre 2008)**. Une loi de Gumbel ajustée sur ces 26 années donne une crue de 100 ans de 70 m³/s (54 à 83 m³/s), cinq fois moins que la crue centennale de l'étude de référence (350 m³/s à Aubagne).
- L'écart ne vient pas d'une erreur : depuis 1997, l'Huveaune n'a connu que des crues peu débordantes (2003, 2008), et 26 ans de mesures ne suffisent pas à estimer un événement centennal. L'étude de référence (EGIS, 2014) est calée sur les crues historiques de 1978 et de 2008.

## Méthode

| Étape | Fichier | Détail |
|---|---|---|
| Données | `src/donnees.py` | Stations Hub'Eau (débits et hauteurs maximaux journaliers depuis 1994-1997, mesures toutes les 5 à 15 min sur 30 jours) ; MNT LiDAR HD à 3 m en tuiles WMS de 6 km, au format flottant, complété par le RGE ALTI ; tracé de l'Huveaune et 170 000 bâtiments de la BD TOPO ; cotes des plus hautes eaux du PPRI ; carreaux Insee ; contour de Marseille (API Géo) |
| Lit | `src/modele.py` | Plus court chemin dans le réseau des tronçons, de Roquevaire à la mer ; fond du lit pris au point bas du LiDAR autour du tracé, lissé et ajusté par une régression isotonique décroissante ; lit mineur retrouvé à moins de 9 m du tracé et 50 cm du fond |
| Terrain relatif et connexion | `src/modele.py` | Altitude au-dessus du fond le plus proche ; hauteur d'eau minimale pour atteindre chaque cellule depuis le lit (reconstruction morphologique), qui laisse au sec les creux protégés par un remblai |
| Hydraulique | `src/modele.py` | Courbes de tarage synthétiques par bief de 500 m : Manning sur la section mouillée tirée du terrain, lit mineur (0,03) et lit majeur séparés, pente moyenne sur 2 km ; débit le long de la rivière selon la forme de la crue de référence ; en direct, interpolation entre les trois stations |
| Exposition | `src/modele.py` | Pour chaque bâtiment, débit à Aubagne à partir duquel il reçoit 20 cm d'eau ; habitants des carreaux Insee répartis selon les logements des bâtiments résidentiels ; 22 bâtiments posés sur le lit (ponts habités, parties couvertes) écartés |
| Restitution | `docs/index.html` | Carte 3D (MapLibre) : hauteurs d'eau recalculées dans le navigateur pour n'importe quel débit, bâtiments touchés en rouge, état en direct lu sur Hub'Eau, hydrogrammes des 7 derniers jours |
| Qualité | `tests/` | 6 tests : terrain relatif et digue, lit retrouvé malgré un tracé décalé, courbe de tarage d'un canal rectangulaire, loi de Gumbel, répartition des habitants, débits de référence le long de la rivière |

```bash
pip install -r requirements.txt
python src/donnees.py      # le premier passage télécharge 10 tuiles de terrain et 170 000 bâtiments
python src/modele.py
pytest -q
```

Le workflow `.github/workflows/jumeau-crues-huveaune.yml` tourne chaque lundi pour les nouveaux maximums journaliers ; l'état en direct est calculé par la page elle-même.

## Limites

- Le modèle est statique : il donne l'enveloppe d'une crue à son maximum, sans temps de propagation, sans laminage ni débordement des affluents. Pour les petites crues, il surestime les débordements : à 64 m³/s (décembre 2008), il touche près de 1 000 bâtiments, alors que cette crue a peu débordé. Il n'a pas vocation à prévoir une crue : c'est le rôle de Vigicrues.
- Les stations sont installées sur des seuils : la relation entre hauteur et débit y dépend du seuil, pas de la formule de Manning. Elles ne servent donc pas au calage de la rugosité, mais à l'état en direct et aux statistiques de crues.
- Le LiDAR voit la surface de l'eau à l'étiage, pas le fond du lit, et efface les bâtiments : la rugosité calée compense ces deux effets.

Données : IGN (LiDAR HD, RGE ALTI, BD TOPO), Hub'Eau (hydrométrie), DDTM des Bouches-du-Rhône (cotes des plus hautes eaux du PPRI de l'Huveaune), DREAL et Agence de l'eau Rhône-Méditerranée (cartographie du TRI Marseille-Aubagne, débits de référence), Insee (Filosofi 2021).

---
© 2025-2026 Linda Ben Rais. Tous droits réservés : consultation libre, aucune réutilisation sans accord écrit (voir [LICENSE](../LICENSE)).
