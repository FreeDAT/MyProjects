# Ce que rapporte vraiment la publicité : test A/B, effet causal et ciblage

Une publicité qui montre une annonce à un client qui allait acheter de toute façon ne rapporte rien. Pour mesurer ce qu'elle provoque vraiment, Criteo a mené des tests d'incrémentalité : une part des internautes, tirée au sort, est privée de publicité. Ce projet lit ces tests comme une équipe d'expérimentation, sur **13,98 millions d'internautes** :
- il vérifie que le test est fiable ;
- il mesure l'effet de la publicité, corrigé et avec son incertitude ;
- il évite le piège classique de la comparaison entre exposés et non-exposés ;
- il cherche qui cibler et jusqu'où pour gagner de l'argent ;
- il dimensionne le test suivant.

> **In English.** Criteo randomly withheld advertising from part of 13.98 million users. This project reads the test like an experimentation team: balance checks, doubly robust (AIPW) effect with confidence intervals, the exposure trap (comparing exposed users overstates the effect 1.8 times), uplift targeting evaluated out of fold, profitability and sizing of the next test. Advertising adds 50% purchases; targeting the top 13-15% more than triples the profit.

**[Tableau de bord](https://freedat.github.io/MyProjects/marketing-incrementalite/docs/)**

## Résultats

### Le test n'est pas parfaitement équilibré, et la différence brute surestime l'effet

- Le groupe publicité représente exactement les 85 % prévus. En revanche, les 12 variables mesurées avant le test diffèrent légèrement entre les deux groupes : jusqu'à 0,049 écart-type, soit 65 fois l'erreur due au hasard du tirage.
- Un modèle devine le groupe à partir de ces variables un peu mieux que le hasard (AUC de 0,509 en validation croisée). C'est la trace de l'assemblage de plusieurs tests par Criteo. L'effet doit donc être estimé en tenant compte de ces variables, ici avec un estimateur doublement robuste (AIPW).

| Pour un million d'internautes | Différence brute | Corrigée (doublement robuste) | Hausse relative corrigée |
|---|---:|---:|---:|
| Visites du site provoquées par la publicité | 10 342 | **7 489** [7 235 ; 7 742] | +19 % |
| Achats provoqués par la publicité | 1 152 | **1 013** [944 ; 1 082] | **+50 %** |

Corriger cet écart fait baisser l'effet de 28 % pour les visites et de 12 % pour les achats. L'ajustement sur les variables d'avant test réduit aussi l'incertitude : la variance de l'effet sur les visites baisse de 31 % avec CUPAC, une variante de CUPED qui s'appuie sur la prévision d'un gradient boosting.

### Le piège : comparer les internautes exposés aux autres

Seuls 3,6 % des internautes du groupe publicité ont réellement vu une annonce. Ce sont des internautes bien plus actifs que la moyenne : 5,4 % d'entre eux achètent, contre 0,19 % dans le groupe témoin. Les comparer au groupe témoin donnerait un effet de +5,2 points, **1,8 fois l'effet réel**. On obtient l'effet de l'annonce sur ceux qui l'ont vue en divisant l'effet moyen par le taux d'exposition (variable instrumentale) : **+2,8 points**. Sans annonce, ces internautes auraient de toute façon acheté à 2,6 %.

### Qui cibler

Chaque internaute est noté par des modèles qui ne l'ont pas vu pendant leur apprentissage. L'effet obtenu en ciblant les mieux notés est ensuite mesuré sur leurs vrais résultats.

| Part des achats provoqués obtenue en ciblant… | 10 % des internautes | 30 % des internautes |
|---|---:|---:|
| selon l'effet estimé de la publicité (DR-learner) | 84 % | 92 % |
| selon la probabilité d'acheter | 86 % | 95 % |
| selon la simple différence de deux modèles | 71 % | 79 % |
| au hasard | 10 % | 30 % |

- **Pour les visites**, le modèle d'effet (DR-learner) cible le mieux : 79 % des visites provoquées dans les 10 % premiers, contre 69 % avec la probabilité de visiter.
- **Pour les achats**, qui sont rares (0,3 %), cibler les internautes les plus susceptibles d'acheter fait aussi bien. La publicité n'atteint que les internautes actifs, et c'est chez eux que se concentre son effet. La simple différence de deux modèles, souvent présentée comme la méthode de base, est nettement moins bonne.
- Même bien ciblée, la publicité paie en grande partie des achats acquis d'avance. Parmi les 10 % d'internautes retenus, 69 % à 70 % des achats auraient eu lieu sans elle.

### Jusqu'où cibler

Prenons une marge de 40 € par achat et un coût de 3 centimes par internaute ciblé. Toucher tout le monde rapporte 9 300 € pour un million d'internautes. Ne cibler que les 13 % à 15 % les mieux classés en rapporte **30 000 à 31 000 €**. Le tableau de bord refait ce calcul pour d'autres hypothèses et dimensionne le test suivant (taille et durée selon l'effet à détecter et la part du groupe témoin). Avec ce test, la plus petite hausse d'achats détectable était de 4,8 %.

## Méthode

| Étape | Fichier | Détail |
|---|---|---|
| Données et contrôles | `src/donnees.py` | Fichier Criteo (311 Mo) chargé dans DuckDB, contrôles en SQL : valeurs binaires, aucun témoin exposé, variables renseignées. Export en Parquet. |
| Modèles | `src/modeles.py` | LightGBM en validation croisée à deux plis. Il prévoit la visite et l'achat avec publicité (μ1) et sans publicité (μ0), ainsi que la probabilité d'être dans le groupe publicité (e). Le DR-learner régresse ensuite, toujours en validation croisée, le résultat corrigé ψ = μ1 − μ0 + T(Y − μ1)/e − (1 − T)(Y − μ0)/(1 − e). |
| Lecture du test | `src/experience.py` | Test du khi-deux sur la répartition, différences standardisées, AUC de la propension. Différence de taux avec intervalle de Wald, CUPAC, AIPW. Effet sur les exposés (estimateur de Wald). Effet minimal détectable et taille d'échantillon. |
| Ciblage | `src/ciblage.py` | Courbes d'effet cumulé et effet par dixième, mesurés par pondération inverse de la probabilité d'appartenir au groupe publicité (Horvitz-Thompson), avec un intervalle de confiance. Part des achats acquis d'avance. |
| Restitution | `docs/index.html` | Contrôles, effets, piège de l'exposition, courbes de ciblage, calcul de rentabilité, calculateur de taille de test. |
| Qualité | `tests/` | 8 tests : répartition, intervalle, correction d'un déséquilibre (AIPW juste même avec un mauvais modèle de résultat), réduction de variance sans biais, effet sur les exposés, taille d'échantillon, courbes de ciblage, validation croisée. |

```bash
pip install -r requirements.txt
python src/donnees.py && python src/modeles.py && python src/experience.py && python src/ciblage.py
pytest -q
```

Le workflow `.github/workflows/marketing-incrementalite.yml` rejoue toute la chaîne à chaque modification, en une dizaine de minutes.

## Limites

- Les variables sont anonymisées : le ciblage dit qui viser, pas pourquoi.
- Le jeu assemble plusieurs tests de plusieurs annonceurs, sans dire lequel : l'effet moyen mélange des campagnes différentes. La correction suppose que les 12 variables suffisent à expliquer le déséquilibre entre groupes.
- La rentabilité ignore la valeur à long terme du client et la saturation publicitaire. La marge et le coût sont des hypothèses.

Données : Criteo AI Lab, *Criteo Uplift Prediction Dataset* v2.1 (Diemert et al., 2018 et 2021), via la copie de scikit-uplift.

---
© 2025-2026 Linda Ben Rais. Tous droits réservés : consultation libre, aucune réutilisation sans accord écrit (voir [LICENSE](../LICENSE)).
