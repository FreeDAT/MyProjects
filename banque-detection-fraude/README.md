# Détection de fraude à la carte bancaire

Un modèle de fraude ne sert que par la décision qu'il déclenche : bloquer un paiement, le faire examiner, ou le laisser passer. Ce projet construit toute la chaîne sur **284 807 paiements réels par carte, dont 492 fraudes** :
- la préparation des données et leurs contrôles en SQL ;
- un score de fraude, puis sa calibration ;
- trois règles d'alerte, comparées sur ce qu'elles coûtent en euros ;
- la surveillance de la dérive des données ;
- une API de score en temps réel, avec les raisons de chaque alerte.

> **In English.** Card fraud detection on 284,807 real payments: calibrated LightGBM score, alert rules compared in euros, drift monitoring and a real-time API. Beyond the score: team sizing (prioritising the alert queue by expected loss instead of probability cuts daily cost by 18%), and an adversarial stress test: when fraudsters imitate honest payments on the model's top three variables, the current model stops almost nothing (1 fraud out of 114), while a model retrained with adapted frauds still stops 64% of the fraud amount at the same alert volume.

**[Tableau de bord](https://freedat.github.io/MyProjects/banque-detection-fraude/docs/)**

## Résultats

On découpe le jeu dans le temps, comme en production : apprentissage sur les 28 premières heures, réglage (arrêt précoce, calibration, choix du seuil) sur les 8 suivantes, évaluation sur les **12 dernières heures**, que le modèle n'a jamais vues (92 198 paiements, 114 fraudes).

| Sur les 12 heures d'évaluation | Régression logistique | Gradient boosting |
|---|---:|---:|
| Précision moyenne (aire sous la courbe précision-rappel) | 0,606 | **0,797** |
| Aire sous la courbe ROC | 0,974 | 0,977 |

Avec 0,17 % de fraudes, l'aire sous la courbe ROC dépasse 0,97 pour tous les modèles et ne les départage pas. La précision moyenne, elle, montre l'écart.

L'évaluation ne compte que 114 fraudes : chaque chiffre a donc une marge d'incertitude. On la mesure par bootstrap en blocs d'une heure (1 000 tirages d'heures avec remise, car les fraudes arrivent par vagues). Intervalle à 90 % de la précision moyenne : **0,73 à 0,84** pour le gradient boosting, 0,46 à 0,72 pour la régression logistique. L'écart entre les deux va de +0,11 à +0,28 et reste positif dans tous les tirages.

### Ce que coûte chaque règle d'alerte

Hypothèses : 5 € par alerte examinée par un analyste, 2 € de gêne pour un client honnête alerté, une équipe qui peut traiter 200 alertes par jour. Toutes sont réglables dans le tableau de bord.

| Règle (ramenée à 24 heures) | Alertes par jour | Fraudes arrêtées | Montant fraudé arrêté | Coût total par jour |
|---|---:|---:|---:|---:|
| Aucune alerte | 0 | 0 / 114 | 0 % | 32 829 € |
| Seuil de probabilité fixe (19 %, choisi sur la période de réglage) | 186 | 85 / 114 | 74 % | **9 486 €** |
| Capacité de l'équipe (200 alertes par jour) | 200 | 86 / 114 | 74 % | 9 578 € |
| Perte attendue (probabilité × montant > coût de l'alerte) | 208 | 40 / 114 | 74 % | 9 900 € |

- **Le modèle divise par 3,5 le coût de la fraude**, soit environ 23 000 € d'économie par jour sur ce flux.
- **Le niveau des coûts est incertain, le classement des règles ne l'est pas.** Le coût par jour du seuil fixe va de 3 400 € à 15 300 € selon les heures tirées : quelques grosses fraudes pèsent lourd. Mais les règles sont comparées sur les mêmes heures, et le seuil fixe coûte moins que la perte attendue dans tous les tirages, de 200 à 600 € par jour.
- Avec ces coûts, les trois règles se tiennent à 5 % près. La règle de la perte attendue arrête deux fois moins de fraudes en nombre, mais autant en euros : la moitié des fraudes sont des paiements de moins de 10 €, qu'elle laisse passer pour examiner les gros paiements, même peu suspects. Plus l'examen d'une alerte coûte cher, plus cette règle prend l'avantage.
- Sur les deux jours, la fraude se concentre la nuit : elle dépasse 1 % des paiements vers 2 h et 4 h du matin, contre 0,17 % en moyenne.

### Surveillance

L'indice de stabilité de population (PSI) entre l'apprentissage et l'évaluation dépasse 0,25, le seuil d'un changement fort, pour plusieurs variables (V1 : 1,53 ; V3 : 1,33). Celui du score lui-même vaut 0,15, ce qui demande de la vigilance. Une partie de cette dérive vient de l'heure : l'évaluation couvre une autre partie de la journée, et les variables anonymisées suivent le rythme de l'activité. En production, ce tableau déclencherait un réapprentissage.

L'API répond en 1,3 ms en médiane (11 ms au 99e centile, premier appel compris), mesure faite dans le CI.

### Combien d'analystes ? Dimensionner l'équipe

Un analyste coûte sa journée, qu'il ait des alertes ou non. Hypothèses : 300 € par analyste et par jour, 60 alertes traitées par analyste et par jour. Pour chaque taille d'équipe, la file est simulée sur les 12 heures d'évaluation, avec deux ordres de priorité.

| Ordre de la file | Équipe la moins coûteuse | Montant fraudé arrêté | Coût total par jour |
| --- | ---: | ---: | ---: |
| Aucune équipe | 0 | 0 % | 32 829 € |
| Probabilité de fraude | 4 analystes | 74 % | 9 830 € |
| **Perte attendue (probabilité × montant)** | **6 analystes** | **83 %** | **8 049 €** |

- **Trier la file par perte attendue coûte 18 % de moins par jour** et arrête 83 % du montant fraudé, contre 74 %.
- **Avec un seul analyste**, la file triée par perte attendue arrête déjà 71 % du montant fraudé, contre 34 % si elle est triée par probabilité : les gros paiements suspects passent en premier.
- Au-delà de 6 analystes, chaque analyste de plus coûte plus en salaire qu'il n'évite de fraude.

### Test de résistance : quand les fraudeurs s'adaptent

Un fraudeur qui sait ce que le modèle regarde peut faire ressembler ses paiements à des paiements honnêtes. On le simule : sur les trois variables qui pèsent le plus dans le score (V14, V22, V4), chaque fraude de l'évaluation est rapprochée d'un vrai paiement honnête tiré au hasard, de 0 % (aucune adaptation) à 100 % (copie exacte de ces trois variables). Parade testée : réapprendre le modèle en ajoutant à l'apprentissage des fraudes ainsi adaptées, avec un seuil qui donne le même volume d'alertes.

| Adaptation des fraudeurs | Montant arrêté, modèle actuel | Montant arrêté, modèle réappris | Fraudes arrêtées, actuel | Fraudes arrêtées, réappris |
| ---: | ---: | ---: | ---: | ---: |
| 0 % | 74 % | 74 % | 85 / 114 | 81 / 114 |
| 50 % | 56 % | 74 % | 70 / 114 | 81 / 114 |
| 75 % | 26 % | 74 % | 31 / 114 | 82 / 114 |
| 100 % | 0 % | 64 % | 1 / 114 | 79 / 114 |

- **Le modèle actuel est fragile** : il repose sur trois variables. Si les fraudeurs les imitent parfaitement, il n'arrête plus qu'une fraude sur 114.
- **Le modèle réappris résiste** : il arrête encore 64 % du montant fraudé face à une imitation parfaite, en apprenant à s'appuyer sur les autres variables.
- **La parade ne coûte presque rien sans attaque** : 74 % du montant arrêté dans les deux cas, précision moyenne de 0,77 contre 0,80, et 12 alertes sur des clients honnêtes au lieu de 8 sur les 12 heures.

## Méthode

| Étape | Fichier | Détail |
|---|---|---|
| Données et contrôles | `src/donnees.py` | CSV chargé dans DuckDB. Contrôles : valeurs manquantes, classe, montants. Retrait des 1 081 doublons exacts : il reste 283 726 paiements et 473 fraudes. |
| Score | `src/fraude.py` | Régression logistique standardisée et LightGBM, avec arrêt précoce sur la perte logarithmique de la période de réglage. Variables : V1 à V28, logarithme du montant, heure. |
| Calibration | `src/fraude.py` | Méthode de Platt sur la période de réglage, pour que la probabilité serve à un calcul de coût. |
| Règles d'alerte | `src/fraude.py`, `docs/` | Seuil fixe au coût minimal sur la période de réglage, capacité journalière, perte attendue. Le bilan de chaque règle : fraudes manquées, examens, gêne des clients honnêtes. |
| Surveillance | `src/fraude.py` | PSI par variable et pour le score. File des alertes expliquées par les valeurs de Shapley des arbres. |
| API | `src/api.py`, `Dockerfile` | FastAPI `POST /score` : probabilité, perte attendue, décision, trois raisons principales. L'image Docker est construite et la latence mesurée dans le CI. |
| Équipe et résistance | `src/robustesse.py` | File d'alertes par taille d'équipe et ordre de priorité. Adaptation des fraudes vers des paiements honnêtes tirés au hasard sur les variables les plus importantes ; réapprentissage avec des fraudes adaptées d'une fraction aléatoire, seuil réglé pour garder le même volume d'alertes sur la période de réglage. |
| Qualité | `tests/` | 8 tests : découpage chronologique, détection et calibration, bilan d'une règle, règles de capacité et de perte attendue, PSI, API, file d'alertes par équipe, adaptation des fraudes. Ils tournent sur de fausses transactions au format réel. |

```bash
pip install -r requirements.txt
python src/donnees.py && python src/fraude.py
uvicorn src.api:app          # http://127.0.0.1:8000/docs
pytest -q
```

## Limites

- Deux jours de données seulement, de septembre 2013. Les fraudeurs changent de méthode, et un vrai système apprend en continu.
- Le test de résistance suppose un fraudeur qui connaît les variables du modèle et peut les modifier librement. Sur des variables anonymisées, c'est un scénario de stress, pas la description d'une attaque réelle. Les coûts d'analyste sont des hypothèses.
- Les variables sont anonymisées par la banque : les raisons d'une alerte ne parlent qu'à elle.
- Les 12 heures d'évaluation ne comptent que 114 fraudes. Les écarts de quelques pour cent entre règles sont dans l'incertitude.

Données : *Credit Card Fraud Detection*, Machine Learning Group de l'ULB et Worldline (Dal Pozzolo et al., 2015).

---
© 2025-2026 Linda Ben Rais. Tous droits réservés : consultation libre, aucune réutilisation sans accord écrit (voir [LICENSE](../LICENSE)).
