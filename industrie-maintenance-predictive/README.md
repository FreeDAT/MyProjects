# Maintenance prédictive de turboréacteurs

Un turboréacteur s'use. Si on le répare après la panne, l'immobilisation coûte cher ; si on l'entretient trop tôt, on jette des heures de vol encore utiles. Ce projet prévoit, cycle de vol après cycle de vol, **combien de cycles il reste à chaque moteur avant la panne**, puis en tire une règle d'entretien chiffrée en euros, et enfin une règle dont **le risque de panne est fixé à l'avance** grâce à la prédiction conforme. Il s'appuie sur la simulation C-MAPSS de la NASA, le jeu de référence du domaine :
- 1 416 moteurs, 265 000 cycles de vol, 21 capteurs ;
- 6 régimes de vol et 2 modes de panne.

> **In English.** Remaining useful life of 1,416 NASA C-MAPSS turbofan engines (LightGBM, 14.2 cycles RMSE on the official test bench), turned into a maintenance policy that costs 37% less per flight cycle than the best fixed interval. Conformal prediction then gives a guaranteed lower bound on remaining life (90.4% coverage for a 90% target on unseen engines), used to schedule maintenance in fixed slots with a failure risk set in advance, without needing the cost of a failure.

**[Tableau de bord](https://freedat.github.io/MyProjects/industrie-maintenance-predictive/docs/)**

## Résultats

### Prévoir la durée de vie restante

Le banc d'essai officiel porte sur 707 moteurs de test, interrompus avant la panne. Chacun est jugé sur son dernier cycle observé, et sa vraie durée de vie restante est publiée par la NASA.

| Jeu | Moteurs | Erreur, régression linéaire | Erreur, LightGBM | Score PHM, LightGBM |
|---|---:|---:|---:|---:|
| FD001 (1 régime, 1 mode de panne) | 100 | 18,9 | **13,5** | 309 |
| FD002 (6 régimes, 1 mode de panne) | 259 | 19,0 | **14,3** | 939 |
| FD003 (1 régime, 2 modes de panne) | 100 | 20,6 | **12,7** | 320 |
| FD004 (6 régimes, 2 modes de panne) | 248 | 22,1 | **14,7** | 1 018 |
| **Ensemble** | 707 | 20,4 | **14,2** | 2 586 |

L'erreur est une erreur quadratique moyenne, en cycles. Un seul modèle traite les quatre jeux, grâce à une normalisation des capteurs dans chaque régime de vol. Le score du concours PHM 2008 pénalise surtout les prévisions trop tardives. Près de la panne, là où la décision se prend, l'erreur absolue moyenne tombe à **3 cycles** dans les 10 derniers cycles et à 4 cycles dans les 10 précédents (validation croisée).

### Quand entretenir

Les trois politiques sont simulées sur les 709 vies complètes. Pour chaque moteur, les prévisions viennent de modèles qui ne l'avaient pas vu. Hypothèses : 100 000 € par panne (remplacement en urgence, immobilisation) et 20 000 € par entretien programmé ; elles sont réglables dans le tableau de bord.

| Politique | Pannes | Cycles de vie perdus | Coût par cycle de vol |
|---|---:|---:|---:|
| Réparer après la panne | 709 | 0 % | 442 € |
| Entretien à intervalle fixe (le meilleur : tous les 140 cycles) | 14 | 38 % | 154 € |
| **Entretien quand la durée de vie prévue passe sous 18 cycles** | **2** | 8 % | **97 €** |

- **La règle prédictive coûte 37 % de moins par cycle de vol que le meilleur intervalle fixe**, et 78 % de moins que la réparation après panne. Elle n'a laissé tomber en panne que 2 moteurs sur 709.
- Les durées de vie vont de 128 à 543 cycles. Un intervalle fixe est donc soit risqué, soit gaspilleur : à 140 cycles, il jette 38 % de la vie des moteurs et laisse encore 14 pannes. La règle prédictive laisse voler les moteurs robustes et arrête tôt les fragiles, en moyenne 19 cycles avant la panne.
- Ce que le modèle regarde le plus : un indice de santé qui combine les capteurs orientés dans le sens de l'usure, la moyenne sur 5 cycles des capteurs s11 et s4, et le nombre de cycles déjà effectués.

### Fixer le risque de panne à l'avance : la prédiction conforme

Une prévision ponctuelle (« il reste 30 cycles ») ne dit pas jusqu'où on peut lui faire confiance. La **prédiction conforme** transforme les erreurs passées du modèle en une **borne basse garantie** : « il reste au moins L cycles, avec une probabilité d'au moins 1 − α ». Elle ne suppose rien sur la forme des erreurs. Comme le modèle se trompe bien moins près de la panne qu'en début de vie, une borne est calibrée par tranche de durée de vie prévue. Calibration sur 354 moteurs, vérification sur les 355 autres et sur le banc d'essai NASA.

| Garantie visée | Couverture, moteurs non vus | Banc NASA (707 moteurs) | Marge près de la panne | En début de vie |
| --- | ---: | ---: | ---: | ---: |
| au moins 90 % | 90,4 % | 88,5 % | 3,6 cycles | 19 cycles |
| au moins 95 % | 94,8 % | 95,0 % | 4,6 cycles | 28 cycles |
| au moins 99 % | 98,8 % | 99,3 % | 6,9 cycles | 41 cycles |

**La garantie tient** sur les moteurs non vus. Sur le banc NASA, elle est un peu courte aux niveaux bas (88,5 % pour 90 %) : ces moteurs sont jugés sur un seul cycle, coupé au hasard, et non sur toute leur vie.

**Application : un entretien par créneaux.** En pratique, on n'entretient pas à n'importe quel cycle mais à des créneaux planifiés. Avec un créneau tous les 10 cycles, la règle « entretenir si la borne à 99 % passe sous 10 cycles » laisse **2 pannes sur 355 moteurs** pour **98 € par cycle de vol**. C'est le coût de la meilleure règle ponctuelle, dont le seuil a été réglé sur les coûts (3 pannes, 98 €).

**L'intérêt : la règle conforme se règle par le risque accepté, sans connaître le coût d'une panne.** La règle ponctuelle a besoin de ce coût pour choisir son seuil. Or un exploitant aérien raisonne en risque admissible, et le coût réel d'une panne en vol est mal connu. Avec un créneau tous les 20 cycles, la borne à 99 % n'a laissé **aucune panne** sur 355 moteurs.

## Méthode

| Étape | Fichier | Détail |
|---|---|---|
| Données et contrôles | `src/donnees.py` | Douze fichiers NASA (apprentissage, test, durées de vie restantes réelles des quatre jeux). Contrôles : cycles consécutifs, valeurs manquantes, durées de vie. |
| Variables | `src/maintenance.py` | Régime de vol déduit des réglages. Capteurs centrés-réduits dans chaque régime : les 6 régimes décalent tous les capteurs. Les capteurs qui ne varient pas sont écartés. Moyennes glissantes sur 5 et 20 cycles, pente sur 20 cycles, indice de santé. |
| Modèle | `src/maintenance.py` | Durée de vie restante plafonnée à 125 cycles, la convention du domaine : en début de vie, rien ne distingue un moteur d'un autre. LightGBM comparé à une régression ridge. Validation croisée en 5 plis groupés par moteur, puis banc d'essai NASA. |
| Politiques | `src/maintenance.py`, `docs/` | Réparation après panne, intervalle fixe de 100 à 400 cycles, seuil de durée de vie prévue de 0 à 100 cycles. Pour chacune : pannes, entretiens, cycles volés, coût par cycle de vol. |
| Prédiction conforme | `src/conforme.py` | Quantile conforme corrigé pour échantillon fini, calibré par tranche de durée de vie prévue (Mondrian). Calibration et évaluation sur deux moitiés disjointes des moteurs. Entretien par créneaux de 5, 10 ou 20 cycles, comparé à une règle ponctuelle dont le seuil est réglé sur les coûts des moteurs de calibration. |
| Qualité | `tests/` | 9 tests : normalisation par régime, pente glissante, apprentissage sur une fausse flotte, score asymétrique, simulation des politiques, lecture des fichiers NASA, couverture conforme, quantile fini, entretien par créneaux. |

```bash
pip install -r requirements.txt
python src/donnees.py && python src/maintenance.py
pytest -q
```

## Limites

- C-MAPSS est une simulation : les vrais moteurs ont des capteurs qui tombent en panne, des maintenances partielles et des historiques incomplets.
- Les coûts sont des hypothèses. La politique optimale change avec le rapport entre le coût d'une panne et celui d'un entretien.
- La règle prédictive simple suppose un entretien immédiat ; la version par créneaux lève cette hypothèse.
- La garantie conforme est marginale : elle vaut en moyenne sur les moteurs qui ressemblent aux moteurs de calibration, pas pour un moteur particulier ni pour un nouveau type de moteur.

Données : NASA Prognostics Center of Excellence, *Turbofan Engine Degradation Simulation Data Set* (Saxena, Goebel, Simon et Eklund, 2008).

---
© 2025-2026 Linda Ben Rais. Tous droits réservés : consultation libre, aucune réutilisation sans accord écrit (voir [LICENSE](../LICENSE)).
