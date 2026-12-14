# Jumeau numérique du réseau TBM : le prévu, le réel, et si…

Le réseau de trams et de bus de Bordeaux Métropole, reconstruit à partir de deux sources :
- ses horaires théoriques (GTFS) ;
- ses flux temps réel (GTFS-RT) : position de chaque véhicule et prévisions de passage, captées toutes les 30 secondes dans GitHub Actions.

Le jumeau mesure la ponctualité et la régularité, compare le réseau prévu au réseau réel pour les habitants de chaque quartier, et simule une coupure du tram A sur le pont de Pierre. Sur la carte, les véhicules circulent en direct : la page décode elle-même les flux.

**[Tableau de bord](https://freedat.github.io/MyProjects/jumeau-transport-bordeaux/docs/)**

## Résultats

Première capture complète : **samedi 12 décembre 2026, de 9 h 24 à 11 h 24** (heure de Paris), 240 relevés sans erreur. Elle donne 26 827 passages réalisés aux arrêts et 204 courses annoncées supprimées. S'y ajoute une capture de test de 12 minutes, la nuit précédente. Un samedi matin n'est pas une heure de pointe de semaine : les captures quotidiennes de 6 h 17 à 9 h 17 s'ajouteront aux résultats au fil des jours.

### Ponctualité

| | Passages observés | À l'heure (1 min d'avance à 5 min de retard) | Retard médian | 9 passages sur 10 sous |
|---|---:|---:|---:|---:|
| Trams | 6 165 | **88 %** | 37 s | 3,3 min |
| Bus | 22 256 | **84 %** | 81 s | 4,8 min |

- **Le tram C est le plus ponctuel (92 %), le tram F le moins (80 %).** Les trams A (90 %) et B (89 %) font mieux que D et E (87 %).
- La ligne de bus 84 n'est à l'heure que pour 59 % de ses passages (retard médian 4,2 min), devant les lignes 20 (70 %) et 1 (71 %).
- **Le retard s'accumule le long des courses** : en moyenne 1,1 min au départ d'un bus, 2,3 min à l'arrivée.

### Régularité des trams

À fréquence élevée, les voyageurs n'attendent pas un horaire mais le prochain tram. L'attente en excès compare l'attente réelle d'un voyageur arrivant au hasard à l'attente prévue. Elle est la plus forte sur le tram D : +1,2 min vers Carle Vernet et +1,4 min vers Mairie du Bouscat, pour 3,7 à 3,8 min prévues. Les trams arrivent par paquets. Sur le tram B, elle atteint +0,4 à +0,6 min ; sur les trams A et C, elle est presque nulle.

### Réseau prévu contre réseau réel

On calcule les temps de trajet depuis six pôles (Gare Saint-Jean, Hôtel de Ville, Quinconces, Mériadeck, Stalingrad, Campus), départs toutes les 10 minutes de 9 h 39 à 10 h 24, vers les quartiers où vivent 782 137 habitants :
- avec les horaires prévus, le temps moyen est de **42,6 min** ;
- avec les horaires réellement observés, courses supprimées retirées, il est de **41,7 min**.

Le réseau réel n'est donc pas plus lent en moyenne ce samedi matin. Les petits retards font parfois attraper une course qu'on aurait ratée à l'heure, ce qui compense les suppressions. L'écart moyen cache cependant des perdants : **5 061 habitants mettent plus de 5 minutes de plus**, notamment au sud de l'agglomération. Les départs de Mériadeck perdent 0,8 min en moyenne.

### Coupure du tram A sur le pont de Pierre

Supprimer le tram A entre Porte de Bourgogne et Stalingrad retire 252 liaisons du réseau. Le temps moyen augmente de **0,6 min** sur l'ensemble des trajets, et de **2,7 min au départ de Stalingrad** (La Bastide). Les autres franchissements de la Garonne desservis par le réseau absorbent une partie des trajets. Aucun quartier ne perd plus de 5 minutes en moyenne sur les six pôles.

## Méthode

| Étape | Fichier | Détail |
|---|---|---|
| Réseau théorique | `src/reseau.py` | GTFS de TBM (data.gouv.fr) : services actifs du jour, horaires en secondes depuis midi moins 12 h (changements d'heure compris), arrêts projetés en mètres |
| Capture temps réel | `src/flux.py` | Flux GTFS-RT `TripUpdates` et `VehiclePositions` lus toutes les 30 secondes (protobuf) ; pour chaque course et chaque arrêt, la dernière prévision vue avant le passage est gardée, et le flux conserve les arrêts déjà desservis avec leur heure réalisée ; courses supprimées repérées ; chaque capture est enregistrée en Parquet et gardée dans le cache d'Actions (40 dernières) |
| Ponctualité | `src/analyses.py` | Retard = heure réalisée moins heure théorique ; « à l'heure » entre 1 minute d'avance et 5 minutes de retard (définition usuelle des réseaux urbains) ; par mode, par ligne, par heure |
| Propagation et régularité | `src/analyses.py` | Retard moyen selon l'avancement dans la course (déciles) ; attente excédentaire aux arrêts de tram (EWT, indicateur de régularité des lignes fréquentes, utilisé notamment à Londres) |
| Réseau prévu contre réseau réel | `src/reseau.py`, `src/analyses.py` | Connection Scan Algorithm sur les horaires théoriques, puis sur les horaires réellement observés (retards interpolés le long de chaque course, courses supprimées retirées) ; correspondances à pied jusqu'à 250 m, accès à pied jusqu'à 600 m ; temps moyens depuis six pôles vers les 6 600 carreaux habités de l'Insee, départs toutes les 10 minutes pendant la période capturée (au plus 90 minutes, en gardant une heure de marge pour finir les trajets) |
| Scénario | `src/analyses.py` | Coupure du tram A entre Porte de Bourgogne et Stalingrad (pont de Pierre) : connexions retirées, itinéraires recalculés, habitants dont le temps de trajet s'allonge |
| Restitution | `docs/index.html` | Carte en direct : la page lit elle-même les flux protobuf (petit décodeur JavaScript) toutes les 30 secondes ; rejeu d'une heure capturée ; tableaux et graphiques ; carte du scénario par carreau |
| Qualité | `tests/` | 6 tests : mini-réseau GTFS, itinéraire avec correspondance, passages et retards, interpolation, coupure, attente excédentaire, dernière prévision retenue |

```bash
pip install -r requirements.txt
python src/flux.py --minutes 60   # capture
python src/analyses.py
pytest -q
```

Le workflow `.github/workflows/jumeau-transport-bordeaux.yml` capte le réseau chaque matin de 6 h 17 à 9 h 17 (heure de Paris en hiver), puis recalcule les analyses ; une capture à la demande peut être lancée avec une durée au choix.

## Limites

- Les retards sont ceux que publie le flux : un passage à un arrêt sans prévision n'est pas compté, et l'heure « réalisée » est la dernière prévision du système d'aide à l'exploitation, pas une mesure indépendante.
- Le calcul d'itinéraires ignore la congestion des véhicules, le temps de montée et les correspondances garanties ; la marche est comptée à vol d'oiseau, à 4,5 km/h.
- Marseille n'a pas été retenue parce que la RTM ne publie en temps réel que des alertes, sans positions ni prévisions de passage.

Données : Bordeaux Métropole et Keolis Bordeaux Métropole Mobilités (GTFS et GTFS-RT de TBM, via data.gouv.fr), Insee (Filosofi 2021).

---
© 2025-2026 Linda Ben Rais. Tous droits réservés : consultation libre, aucune réutilisation sans accord écrit (voir [LICENSE](../LICENSE)).
