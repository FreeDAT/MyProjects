# Péage urbain de New York : moins de trajets, plus de vitesse ?

Le 5 janvier 2025, New York a mis en place le premier péage urbain des États-Unis : Manhattan au sud de la 60e rue (incluse). Les voitures paient à l'entrée ; les taxis et VTC paient un péage par trajet, à la charge du passager, pour chaque trajet qui entre dans la zone, en sort, y circule ou la traverse : **0,75 $** pour un taxi, **1,50 $** pour un VTC à grand volume (Uber, Lyft).

Ce projet lit **tous les trajets en taxi et en VTC publiés par la Taxi & Limousine Commission depuis 2009 : 3,6 milliards de lignes, 76 Go de Parquet**, avec DuckDB, dans GitHub Actions, en une quinzaine de minutes. Il mesure ce que le péage a changé pour les courses et pour la vitesse de circulation.

**[Tableau de bord](https://freedat.github.io/MyProjects/peage-urbain-new-york/docs/)**

## Résultats

### Le péage par trajet n'a pas fait baisser les courses

| VTC (Uber, Lyft), témoin : reste de Manhattan | Rupture 2025 | Placebo (2024) | Rupture 2026 |
|---|---:|---:|---:|
| Trajets qui touchent la zone | **0,0 %** ± 1,4 | +1,9 % ± 2,9 | −5,4 % ± 2,3 |
| Trajets entièrement dans la zone | **−0,2 %** ± 1,5 | +1,5 % ± 2,9 | −3,4 % ± 2,4 |
| Trajets qui touchent la zone (témoin : hors de Manhattan) | −1,6 % ± 1,8 | −2,8 % ± 2,8 | −5,6 % ± 3,2 |

La zone perdait déjà des courses face au reste de la ville avant le péage (−3,3 % de 2023 à 2024). Une fois cette tendance retirée, 2025 ne montre aucun décrochage : 1,50 $ de plus sur une course n'a pas changé la demande de façon mesurable. En 2026, les courses touchant la zone reculent de 5 % de plus que la tendance, sans cause identifiée dans ces données.

### La circulation est plus fluide dans la zone, et ralentit juste au nord

| Vitesse des VTC | Rupture 2025 | Placebo (2024) |
|---|---:|---:|
| Dans la zone, témoin : reste de Manhattan | **+5,4 %** ± 1,1 | +1,4 % ± 1,1 |
| Dans la zone, heures de plein tarif | **+5,6 %** ± 1,3 | +1,6 % ± 1,2 |
| Dans la zone, la nuit | +4,3 % ± 1,2 | +1,6 % ± 1,0 |
| Dans la zone, témoin : hors de Manhattan | +3,2 % ± 1,1 | +2,1 % ± 1,0 |
| Reste de Manhattan, témoin : hors de Manhattan | **−2,1 %** ± 0,8 | +0,7 % ± 0,7 |

- Les VTC circulent environ **5 % plus vite dans la zone** qu'attendu au vu du reste de Manhattan, et le gain tient en 2026 (+5,3 %). Pour les taxis jaunes, le gain est de +4,4 % aux heures de plein tarif, contre +1,9 % la nuit.
- Une partie de cet écart vient du **ralentissement juste au nord de la 60e rue** (−2,1 % face aux autres arrondissements) : le trafic évite la zone et se reporte. Face aux autres arrondissements, le gain dans la zone est de +3,2 %, mais le placebo y est déjà de +2,1 % : ce témoin est moins stable.
- Le gain existe aussi la nuit, quand le péage des voitures est réduit et la circulation fluide : tout ne relève pas de la décongestion. Les vitesses sont mesurées sur les courses de taxis et de VTC, pas sur l'ensemble du trafic.

Ordres de grandeur pour les VTC : 13,4 km/h dans la zone en 2024 contre 13,5 km/h en 2025, alors que la vitesse baissait partout ailleurs (17,7 → 17,4 km/h dans le reste de Manhattan, 21,4 → 21,2 km/h hors de Manhattan).

### Qui paie ?

- **150 millions de dollars** de péage payés en 2025 par les passagers des taxis et des VTC, dont 117 millions pour les VTC touchant la zone.
- 98,9 % des courses en VTC qui touchent la zone paient le péage (97,2 % pour les taxis jaunes). 2,9 % des courses en VTC qui n'y commencent ni n'y finissent paient aussi : elles la traversent.
- La zone de péage est **retrouvée à partir des données** : un trajet qui commence et finit dans la même zone de taxi ne paie que si cette zone est dans la zone de péage. Les 38 zones obtenues sont exactement celles de la carte de la MTA (89 % des trajets internes paient dans la zone, 0,2 % ailleurs).

Ces résultats vont dans le sens des chiffres de la MTA, qui ne portent pas sur les mêmes mesures : 11 % de véhicules en moins entrant dans la zone en 2025 et plus de 550 millions de dollars de recettes au total.

## Méthode

| Étape | Fichier | Détail |
|---|---|---|
| Zones | `src/zones.py` | Table et contours des 265 zones de taxi, zone de péage déduite des trajets internes qui paient (2025), carte en GeoJSON |
| Agrégation | `src/agregats.py` | 461 fichiers mensuels Parquet (taxis jaunes depuis 2009, verts depuis 2014, VTC depuis 2019) téléchargés, résumés par DuckDB (jour × heure × catégorie de départ × catégorie d'arrivée) puis supprimés ; colonnes détectées fichier par fichier car leurs noms ont changé depuis 2009 ; résumés mis en cache, seuls les nouveaux mois sont recalculés |
| Analyses | `src/analyses.py` | Différence de différences quotidienne d'une année sur l'autre (même jour de la semaine, 364 jours plus tôt), rupture de tendance avec placebo sur 2024, erreurs-types de Newey-West ; vitesses sur les trajets plausibles (1 min à 3 h, 0,1 à 50 miles, 1 à 60 mph) |
| Restitution | `docs/index.html` | Effets mois par mois, tableau des effets, carte des zones, péage payé, série depuis 2009 |
| Qualité | `tests/` | 7 tests : agrégation sur l'ancien et le nouveau format, durée des VTC, catégories de zones, effet injecté retrouvé, placebo nul, rupture de tendance, erreurs de Newey-West |

```bash
pip install -r requirements.txt
python src/zones.py
python src/agregats.py        # environ 15 minutes, 76 Go téléchargés au fil de l'eau
python src/analyses.py
pytest -q
```

## Choix et limites

- **Témoin** : le reste de Manhattan est le plus proche de la zone. Les autres arrondissements ne conviennent pas pour les taxis jaunes : leurs courses y ont été multipliées par plus de cinq entre 2022 et 2025.
- **Tendance** : la zone suivait déjà sa propre évolution avant le péage. L'effet est mesuré comme une rupture par rapport à la tendance 2023-2024, et le même calcul appliqué à 2024 (placebo) doit être nul.
- Les données décrivent les taxis et les VTC, pas les voitures particulières ni les camions.

Sources : [NYC Taxi & Limousine Commission, trip record data](https://www.nyc.gov/site/tlc/about/tlc-trip-record-data.page) ; [avis TLC 24-10 sur le péage par trajet](https://nyc.gov/assets/tlc/downloads/pdf/industry-notices/industry_notice_24_10_english.pdf) ; bilans de la MTA et du gouvernement de l'État de New York (janvier 2026).

---
© 2025-2026 Linda Ben Rais. Tous droits réservés : consultation libre, aucune réutilisation sans accord écrit (voir [LICENSE](../LICENSE)).
