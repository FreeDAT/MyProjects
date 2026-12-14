# Déchets ménagers : où en est chaque collectivité ?

Combien de kilos de déchets produit un habitant, quelle part est triée, où finissent les déchets, et chaque collectivité fait-elle mieux ou moins bien que des territoires comparables ? Ce projet exploite les **enquêtes collecte et traitement de l'ADEME (base SINOE)** pour toutes les collectivités françaises chargées de la collecte, mesure la trajectoire nationale vers l'objectif légal de **-15 % de déchets ménagers et assimilés (DMA) par habitant en 2030 par rapport à 2010**, et compare chaque collectivité à ses **pairs de même typologie d'habitat**.

**[Tableau de bord](https://freedat.github.io/MyProjects/dechets-collectivites-ademe/docs/)**

## Pourquoi comparer aux pairs

Une moyenne nationale ne dit pas grand-chose à un élu ou à un directeur de service déchets : une station touristique produit deux fois plus de déchets par habitant permanent qu'une ville dense, et un territoire rural apporte davantage en déchèterie. L'ADEME classe chaque collectivité dans une typologie (urbain dense, urbain, mixte à dominante urbaine ou rurale, rural avec ville centre, rural dispersé, touristique). Le tableau de bord place chaque collectivité dans la distribution de sa typologie : médiane, quartiles, rang, et évolution depuis sa première année d'enquête complète.

## Résultats

Les chiffres ci-dessous sont recalculés à chaque exécution du workflow (voir `outputs/resultats.json`).

<!-- RESULTATS -->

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
