# Déchets ménagers : où en est chaque collectivité ?

Combien de kilos de déchets produit un habitant, quelle part est triée, où finissent les déchets, et chaque collectivité fait-elle mieux ou moins bien que des territoires comparables ? Ce projet exploite les **enquêtes collecte et traitement de l'ADEME (base SINOE)** pour toutes les collectivités françaises chargées de la collecte, mesure la trajectoire nationale vers l'objectif légal de **-15 % de déchets ménagers et assimilés (DMA) par habitant en 2030 par rapport à 2010**, et compare chaque collectivité à ses **pairs de même typologie d'habitat**.

**[Tableau de bord](https://freedat.github.io/MyProjects/dechets-collectivites-ademe/docs/)**

## Pourquoi comparer aux pairs

Une moyenne nationale ne dit pas grand-chose à un élu ou à un directeur de service déchets : une station touristique produit deux fois plus de déchets par habitant permanent qu'une ville dense, et un territoire rural apporte davantage en déchèterie. L'ADEME classe chaque collectivité dans une typologie (urbain dense, urbain, mixte à dominante urbaine ou rurale, rural avec ville centre, rural dispersé, touristique). Le tableau de bord place chaque collectivité dans la distribution de sa typologie : médiane, quartiles, rang, et évolution depuis sa première année d'enquête complète.

## Résultats

Les chiffres ci-dessous sont recalculés à chaque exécution du workflow (voir `outputs/resultats.json`).

Collectivités aux flux complets, années d'enquête complètes, déchets hors gravats :

| Année | Collectivités | Population couverte | DMA kg/hab | dont ordures résiduelles | Part triée |
|---|---:|---:|---:|---:|---:|
| 2009 | 861 | 33,0 M | 518 | 280 | 46 % |
| 2013 | 874 | 41,5 M | 499 | 246 | 51 % |
| 2017 | 998 | 64,2 M | 495 | 239 | 52 % |
| 2021 | 1 011 | 64,6 M | 518 | 234 | 55 % |
| 2023 | 992 | 67,6 M | **480** | **218** | 55 % |

- **Trajectoire 2030 non tenue** : 480 kg par habitant en 2023, soit **-6,7 % depuis 2010** (référence : moyenne 2009 et 2011, 515 kg). La cible légale est de 438 kg en 2030. Au rythme des dernières années (-0,6 kg par an), on serait à environ 491 kg en 2030 : la cible ne serait pas atteinte.
- **Les ordures résiduelles baissent bien plus vite** que le total (280 à 218 kg, -22 %) : le tri progresse, mais les apports en déchèterie augmentent (128 à 147 kg).
- **La typologie compte** : médiane de 373 kg en urbain dense, 482 kg en rural dispersé, 809 kg en zone très touristique. Comparer une collectivité à la moyenne nationale n'a pas de sens.
- **Destination** (2021, dernière année publiée) : 33 % de valorisation matière et 16 % de valorisation organique, contre 22 % et 14 % en 2009 ; le stockage passe de 26 % à 16 % des DMA (11,5 à 8,3 millions de tonnes).
- **Qualité des données** : 7 484 lignes sur 19 993 n'ont pas d'ordures résiduelles déclarées (flux incomplets, surtout avant 2017, quand un autre syndicat collectait les OMR) et sont exclues ; c'est pourquoi la population couverte double entre 2009 et 2017. Sans ce filtre, la tendance nationale était faussée (OMR à 139 kg en 2009).

## Méthode

| Étape | Fichier | Détail |
|---|---|---|
| Données | `src/telecharger.py` | Quatre jeux SINOE téléchargés depuis l'API data-fair de l'ADEME (pagination complète) : performances en kg/hab, tonnages par flux, typologie et population de chaque collectivité, destination des DMA par filière de traitement et par département |
| Indicateurs | `src/indicateurs.py` | kg par habitant par flux (hors gravats), part triée, années d'enquête complètes repérées par la population couverte, tendance nationale pondérée par la population, trajectoire 2030, médianes et rangs par typologie, évolution de chaque collectivité, destination par département |
| Qualité | `src/indicateurs.py` | Comparaison de nos kg/hab aux performances publiées par l'ADEME, exclusion des valeurs hors de 150 à 2 500 kg/hab des moyennes et comparaisons, comptage des lignes sans typologie |
| Restitution | `docs/index.html` | Trajectoire 2030, composition de la poubelle, fiche de chaque collectivité face à ses pairs (recherche), typologies, destination, départements |
| Tests | `tests/` | 9 tests sur des données synthétiques au format de l'API : kg/hab, population déduite, années partielles, valeurs aberrantes, objectif 2030, comparaison aux pairs, évolution, destination, chaîne complète |
| Automatisation | `.github/workflows/dechets-collectivites-ademe.yml` | Tests, téléchargement et calcul à chaque modification et chaque mois ; résultats publiés par le workflow |

```bash
pip install -r requirements.txt
python src/telecharger.py
python src/indicateurs.py
pytest -q
```

## Limites et hypothèses

- Les années d'enquête paires ne couvrent souvent qu'une partie des collectivités : elles sont exclues de la tendance nationale, de façon automatique (seuil de 90 % de la population maximale observée).
- L'année est l'« année d'enquête » publiée par l'ADEME.
- Les collectivités fusionnent : l'évolution individuelle n'est calculée que pour un même code collectivité présent sur au moins six ans.
- Une collectivité est rattachée à un seul département par l'ADEME, même si elle en couvre plusieurs : les chiffres départementaux sont approchés.
- L'objectif de réduction des déchets admis en stockage (-50 % en 2025 par rapport à 2010) porte sur tous les déchets non dangereux non inertes ; la destination des seuls DMA est donnée ici à titre indicatif.
- Les territoires touristiques rapportent les déchets des visiteurs à la population permanente, ce qui gonfle les kg par habitant : d'où la comparaison par typologie.

Sources : [ADEME, base SINOE, data.ademe.fr](https://data.ademe.fr/) (Indicateurs COLLECTE – Performance, Indicateurs COLLECTE – Tonnage des flux, Indicateurs ACTEUR, Destination des DMA collectés par type de traitement) ; objectifs de prévention et de valorisation : Code de l'environnement, article L541-1.

---
© 2025-2026 Linda Ben Rais. Tous droits réservés : consultation libre, aucune réutilisation sans accord écrit (voir [LICENSE](../LICENSE)).
