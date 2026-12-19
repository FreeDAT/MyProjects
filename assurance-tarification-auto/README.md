# Moteur de tarification automobile

Un assureur auto fixe ses prix à partir d'une estimation : combien de sinistres un conducteur va causer dans l'année, et combien ils coûteront. Ce projet construit ce moteur de prix de bout en bout, sur **677 991 contrats réels d'un assureur français et leurs 26 444 sinistres** :
- la préparation des données en SQL, avec des contrôles de qualité ;
- deux tarifs concurrents : le modèle linéaire généralisé des actuaires et un gradient boosting ;
- leur comparaison sur des contrats mis de côté ;
- une simulation de marché qui chiffre ce que coûte un tarif moins précis ;
- une API de cotation et un tableau de bord où l'on obtient un devis.

> **In English.** A motor insurance pricing engine on 677,991 real French policies: actuarial GLM against gradient boosting (Gini 0.296 → 0.319), rating grid, quote API. An eight-year market simulation shows the adverse selection spiral: the insurer with the less accurate tariff falls from 50% to 33% market share and raises prices by 10.8%. A fairness audit with bootstrap intervals shows the more accurate model is not less fair, and flags the two groups both tariffs overcharge.

**[Tableau de bord](https://freedat.github.io/MyProjects/assurance-tarification-auto/docs/)**

## Résultats

Les deux tarifs apprennent sur 80 % des contrats, tirés au hasard. Ils sont jugés sur les 136 133 contrats restants, qu'ils n'ont jamais vus.

| Sur les contrats de test | Modèle linéaire | Gradient boosting |
|---|---:|---:|
| Fréquence des sinistres : déviance expliquée, par rapport à une fréquence unique | 4,5 % | **5,3 %** |
| Coût moyen d'un sinistre : déviance expliquée, par rapport à un coût unique | 0,0 % (coût unique retenu) | 0,0 % |
| Pouvoir de classement de la prime (indice de Gini) | 0,296 | **0,319** |
| Primes pures prévues / coût réel des sinistres | 101,4 % | 100,7 % |

- **Le gradient boosting classe mieux les risques.** Dans les 10 % de contrats où il demande nettement plus que le modèle linéaire (+32 % en médiane), les sinistres réels coûtent 1,54 fois la moyenne. Il prévoyait 1,73, le modèle linéaire 1,22. Dans les 10 % de contrats où il demande nettement moins, le coût réel est de 1,06 fois la moyenne. Il prévoyait 0,91, le modèle linéaire 1,29.
- **Ce qui fait le prix, c'est la fréquence des sinistres, pas leur coût.** Avec ces variables, aucun des deux modèles ne prévoit le coût moyen d'un sinistre mieux qu'une moyenne unique. La sélection des variables du coût se fait par validation croisée en 5 plis avec la règle d'un écart-type : l'âge et le bonus-malus baissent la déviance de 0,4 %, bien moins que l'erreur type entre plis (3,7 %). Le modèle retient donc un coût unique, et la prime pure suit la fréquence. Une première version gardait ces deux variables : elles dégradaient le coût sur les contrats de test.
- **Le bonus-malus pèse le plus dans le prix**, devant l'âge du conducteur, la densité de la commune et la région.
- **Un tarif moins précis coûte cher face à un concurrent mieux équipé.** Au départ, deux assureurs se partagent les clients au hasard. L'assureur A tarifie avec le modèle linéaire, B avec le gradient boosting, avec le même chargement de 25 %. Après un seul renouvellement, le rapport sinistres / primes de A passe de **78,9 % à 83,4 %**, contre 81,0 % pour B. A garde les clients qu'il fait payer trop peu et perd ceux qu'il fait payer trop cher : c'est l'antisélection. Hypothèses de comportement : 90 % des clients restent si les prix sont égaux, sensibilité au prix de 8. Elles sont réglables dans le tableau de bord, qui fait le calcul sur un échantillon de 25 000 contrats de test.
- **Changer de tarif bouleverse les prix individuels.** Passer du modèle linéaire au gradient boosting ferait baisser de plus de 5 % la prime de 47 % des assurés et augmenter de plus de 5 % celle de 29 %. Pour 11 % des assurés, la hausse dépasserait 20 %. En pratique, ces hausses sont plafonnées et étalées.

### Huit ans de concurrence : la spirale de l'antisélection

La simulation est prolongée sur huit renouvellements, sur les 136 133 contrats de test. Chaque année, chaque assureur constate son rapport sinistres / primes et corrige son niveau de prix pour revenir à sa cible de 80 %, avec au plus 15 % de hausse ou de baisse par an.

| Année | Part de marché de A | Prix de A | S/P de A | S/P de B | Résultat de A | Résultat de B |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 0 | 50,0 % | – | 78,9 % | 79,5 % | 1,66 M€ | 1,61 M€ |
| 1 | 48,3 % | −1,4 % | 84,5 % | 81,6 % | 1,16 M€ | 1,38 M€ |
| 4 | 39,4 % | +7,7 % | 80,8 % | 80,1 % | 1,30 M€ | 1,73 M€ |
| 8 | 33,1 % | +10,8 % | 80,3 % | 80,0 % | 1,17 M€ | 1,92 M€ |

- **Chaque hausse de A pour couvrir ses sinistres fait partir ses meilleurs clients**, ce qui appelle une nouvelle hausse. En huit ans, A passe de 50 % à 33 % du marché, augmente ses prix de 10,8 % et gagne 1,17 M€ par an contre 1,92 M€ pour B.
- **Ce n'est pas un effondrement mais une érosion continue** : A retrouve son rapport sinistres / primes cible, mais sur un portefeuille plus petit et plus risqué.

### Audit d'équité : chaque groupe paie-t-il son risque ?

Pour chaque groupe d'assurés des contrats de test, on rapporte les primes pures prévues au coût réel des sinistres (100 % : le groupe paie son risque). Un bootstrap donne l'intervalle à 95 % : un écart à l'intérieur de l'intervalle s'explique par le hasard des sinistres.

- **Le tarif plus précis n'est pas plus inéquitable.** Écart moyen à 100 % par âge du conducteur : 4,3 % pour le modèle linéaire, 4,4 % pour le gradient boosting. Par région : 8,6 % contre 7,8 %. Par zone de densité : 5,7 % contre 5,3 %.
- **La plupart des écarts sont dans le bruit.** Les jeunes conducteurs de 21 à 25 ans paient 104 % à 109 % de leur risque, mais l'intervalle va de 89 % à 126 % : rien ne permet de conclure.
- **Deux groupes paient nettement plus que leur risque, avec les deux tarifs** : les bonus-malus de 76 à 90 (116 % avec le modèle linéaire, 122 % avec le gradient boosting) et les véhicules de 5 chevaux fiscaux (115 % et 114 %). C'est ce qu'un actuaire irait examiner en premier avant la prochaine révision du tarif. Le gradient boosting a aussi deux écarts tout juste significatifs : les 26-30 ans (113 %) et la zone B, qui paie moins que son risque (86 %).
- Le sexe n'est pas dans les données, et il est de toute façon interdit en tarification dans l'Union européenne depuis 2012. L'audit porte sur les variables du tarif et sur l'âge, la variable la plus sensible qui reste autorisée.

## Le produit

| Brique | Fichier | Contenu |
|---|---|---|
| Données et qualité | `src/donnees.py`, `sql/` | Fichiers du paquet CASdatasets chargés dans DuckDB, puis transformés en SQL : contrats propres, puis table de tarification. Huit contrôles bloquants : unicité, exposition, rattachement des sinistres, cohérence des nombres de sinistres, plages de valeurs, champs renseignés. |
| Sinistres graves | `sql/modeles.sql`, `src/tarif.py` | Sinistres plafonnés à 50 000 €. La part au-delà (88 sinistres, 23 % du coût total) est répartie entre toutes les années d'assurance, soit 45 € par an. |
| Tarif actuariel | `src/tarif.py` | Régression de Poisson avec l'exposition en décalage pour la fréquence, régression Gamma pondérée pour le coût moyen, classes tarifaires et niveau de référence le plus exposé. Les coefficients forment directement la grille tarifaire, avec leurs intervalles de confiance. |
| Gradient boosting | `src/tarif.py` | LightGBM, objectifs Poisson et Gamma, arrêt précoce, prime obligée de croître avec le bonus-malus. Valeurs de Shapley des arbres pour expliquer chaque prime. |
| Évaluation | `src/tarif.py` | Déviances, courbes de Lorenz et indice de Gini, comparaison des deux tarifs par décile de leur écart (« double lift »), calibration globale. |
| Simulation de marché | `src/tarif.py`, `docs/` | Deux assureurs, choix des clients selon un modèle logistique de fidélité et de sensibilité au prix, sinistres réels des contrats de test. Version sur huit ans : correction annuelle du niveau de prix vers le rapport sinistres / primes cible, plafonnée à 15 %. |
| Audit d'équité | `src/tarif.py`, `docs/` | Primes prévues / coût réel par âge, zone, région, bonus-malus et puissance, intervalles à 95 % par bootstrap de Poisson. |
| API de cotation | `src/api.py`, `Dockerfile` | FastAPI : `POST /devis` renvoie les primes pure et commerciale des deux tarifs, la grille appliquée et la contribution de chaque variable. Elle tourne dans une image Docker construite à chaque modification. |
| Tableau de bord | `docs/index.html` | Devis calculé dans la page, avec la grille du modèle linéaire et les arbres exportés du gradient boosting. Grille tarifaire, comparaison des modèles, simulateur de marché, impact du changement de tarif. |
| Qualité du code | `tests/` | 9 tests : préparation SQL et contrôles, classes tarifaires, effets retrouvés par le modèle linéaire, indice de Gini, arbres exportés identiques au modèle, simulation de marché, API, spirale d'antisélection, audit d'équité. |

```bash
pip install -r requirements.txt
python src/donnees.py        # télécharge les deux fichiers, prépare et contrôle les données
python src/tarif.py          # tarifs, évaluation, simulation, fichiers du tableau de bord
uvicorn src.api:app          # API sur http://127.0.0.1:8000/docs
pytest -q
```

Le workflow `.github/workflows/assurance-tarification-auto.yml` rejoue toute la chaîne à chaque modification : tests, données, tarifs, appel de l'API, image Docker, publication.

## Limites

- Les contrats couvrent une seule période et ne disent pas l'année d'observation : la comparaison se fait sur des contrats tirés au hasard, pas sur une année future. Elle ne mesure donc pas la dérive d'un tarif dans le temps.
- Les variables sont celles du jeu de données, sans le sexe (de toute façon interdit en tarification dans l'Union européenne), sans l'historique de sinistres et sans le prix du véhicule. Un vrai tarif utilise bien plus d'informations.
- La simulation de marché repose sur des hypothèses de comportement des clients et ignore les frais d'acquisition. Dans la version sur huit ans, les deux assureurs ne réagissent qu'en corrigeant leur niveau de prix, sans revoir leur modèle. Elle montre un mécanisme, l'antisélection, pas une prévision de résultat.
- L'audit d'équité mesure l'équité actuarielle (chacun paie son risque), pas l'équité au sens d'un traitement égal des groupes : les deux notions peuvent s'opposer.

Données : freMTPL2freq et freMTPL2sev, paquet R CASdatasets (Dutang et Charpentier), portefeuille de responsabilité civile automobile d'un assureur français.

---
© 2025-2026 Linda Ben Rais. Tous droits réservés : consultation libre, aucune réutilisation sans accord écrit (voir [LICENSE](../LICENSE)).
