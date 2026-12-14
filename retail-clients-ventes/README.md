# Pilotage clients et ventes d'un distributeur alimentaire

Les tickets de caisse de **400 162 porteurs de la carte de fidélité de X5 Retail Group**, du 22 novembre 2018 au 18 mars 2019 : **45,8 millions de lignes**, 8,05 millions de tickets, 13 882 magasins, 3,44 milliards de roubles d'achats. Le projet construit en SQL l'entrepôt qu'utiliserait une direction commerciale, puis répond à ses questions :
- quelle activité, jour par jour ;
- quels magasins font les ventes ;
- quels segments de clients ;
- comment évoluent les cohortes ;
- que vont dépenser les clients le mois prochain, et lesquels vont réduire leurs achats.

**[Tableau de bord](https://freedat.github.io/MyProjects/retail-clients-ventes/docs/)**

## Résultats

### D'abord, un biais de sélection

**Tous les clients du jeu font un achat après le 18 février 2019** : le jeu a été constitué à partir de clients encore actifs en fin de période, sans doute pour la campagne de SMS étudiée par le concours. Les données sont donc sélectionnées sur leur résultat, ce qui a trois conséquences :
- la vraie attrition (les clients qui partent) ne peut pas être mesurée. La prévision porte donc sur les fortes baisses d'achats ;
- la hausse de l'activité au fil des semaines vient en partie de cette sélection ;
- 38 % des clients achètent dès la première semaine observée : leur historique commence avant les données.

Le tableau de bord montre ce diagnostic en premier. Toutes les analyses qui suivent sont à lire avec lui.

### Activité, magasins, segments

- **Panier moyen : 428 roubles**, 20 tickets par client en 117 jours.
- Le 30 décembre, veille du réveillon, le chiffre d'affaires atteint **2 fois celui d'un jour médian**. Les premiers jours de janvier, fériés en Russie, sont parmi les plus calmes de la période.
- Les 10 % de magasins qui vendent le plus aux clients du jeu font 25 % de leurs achats, les 20 % premiers 40 %. Un client fréquente en moyenne 2,9 magasins.
- Les « champions » (achats récents et fréquents) sont 25 % des clients et font **43 % du chiffre d'affaires**. Les « endormis » sont 25 % des clients pour 10 % du chiffre d'affaires.

### Prévoir le mois suivant, client par client

La prévision se place au 19 février 2019 et porte sur les 28 jours suivants. Pour chacun des 380 083 clients déjà vus, 22 variables sont calculées en SQL sur son historique. Chaque client est ensuite prévu par un modèle appris sur d'autres clients.

| Chiffre d'affaires des 28 jours suivants | Total | Écart total | Erreur client par client |
|---|---:|---:|---:|
| Réalité | 956,8 M ₽ | | |
| Somme des prévisions du modèle (LightGBM) | 950,2 M ₽ | **−0,7 %** | **46 %** |
| Mois précédent reconduit | 828,7 M ₽ | −13,4 % | 53 % |

- **16 % des clients actifs divisent leurs achats au moins par deux** le mois suivant. Le modèle les repère avec une AUC de **0,71**, contre 0,58 pour une régression logistique sur la récence, le nombre de tickets récents et la tendance.
- Dans le dixième de clients jugé le plus à risque, 38 % baissent réellement leurs achats. Ces clients pesaient 15 % des achats du mois précédent, et ils ont dépensé **49 millions de roubles de moins** le mois suivant. C'est la cible d'une action de fidélisation.
- Les segments récence-fréquence classiques ne distinguent presque pas ces clients : la part de fortes baisses ne va que de 15 % à 20 % d'un segment à l'autre. Le signal vient surtout de la tendance des dépenses récentes.

## Méthode

| Étape | Fichier | Détail |
|---|---|---|
| Entrepôt | `src/donnees.py`, `sql/entrepot.sql` | Lignes de tickets et référentiel clients chargés dans DuckDB, puis modèle en étoile : clients, tickets, magasins, ventes par magasin et par jour. 28 identifiants de ticket partagés par deux clients sont écartés. |
| Qualité | `sql/controles.sql` | Sept contrôles : clés manquantes, tickets ambigus, montants négatifs (567), clients absents du référentiel, âges aberrants (1 779 mis à vide), cohérence entre les lignes et le total du ticket (8 % d'écarts de plus de 5 %, dus aux remises). |
| Analyses | `src/analyses.py` | Activité quotidienne et hebdomadaire, courbe de concentration des magasins, cohortes par trimestre d'obtention de la carte, segments par quintiles de récence et de fréquence. |
| Prévision | `src/analyses.py` | Variables construites en SQL (récence, fréquence, dépenses sur 14, 28 et 56 jours, tendance, panier, magasins, points de fidélité, ancienneté, âge). LightGBM avec un objectif Tweedie pour la dépense et binaire pour la forte baisse, en validation croisée à deux plis sur les clients. Comparaison avec le mois précédent reconduit et avec une régression logistique simple. |
| Restitution | `docs/index.html` | Diagnostic de sélection, activité, segments, magasins, cohortes, prévision du total et des baisses, contrôles. |
| Qualité du code | `tests/` | 4 tests : entrepôt et contrôles SQL sur un mini-jeu, notes et segments, variables et cible de prévision, déciles. |

```bash
pip install -r requirements.txt
python src/donnees.py      # 611 Mo à télécharger, environ 2 minutes dans DuckDB
python src/analyses.py
pytest -q
```

## Limites

- Le jeu est sélectionné sur l'activité de fin de période (voir plus haut). Une vraie mesure de l'attrition demande tous les porteurs de carte, actifs ou non.
- Les produits sont anonymisés et sans catégorie : pas d'analyse par rayon.
- Les montants sont ceux des porteurs de carte du jeu, pas le chiffre d'affaires des magasins.

Données : X5 Retail Group, concours RetailHero (2019), copie de scikit-uplift.

---
© 2025-2026 Linda Ben Rais. Tous droits réservés : consultation libre, aucune réutilisation sans accord écrit (voir [LICENSE](../LICENSE)).
