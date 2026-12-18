# Moteur de décision de crédit explicable et rejouable

Dans une banque, une assurance ou une fintech, un modèle ne sert à rien tant qu'il n'est pas branché dans un service qui décide, trace et peut se justifier. Le régulateur, l'audit interne et le client demandent tous la même chose : **pourquoi cette décision, avec quelle version du modèle et des règles, et obtiendrait-on la même aujourd'hui ?** Ce projet est ce service : une **API FastAPI** sur **PostgreSQL** (schéma géré par **Alembic**), livrée en **Docker**, qui combine une grille de score lisible et une politique de crédit versionnée, journalise chaque décision et sait la **rejouer**.

> **In English.** A credit decision service as it would run in production: FastAPI on PostgreSQL (Alembic migrations), shipped in Docker, combining an explainable scorecard with a versioned YAML credit policy. Every decision is logged with its reasons and artefact fingerprints and can be replayed: 300 out of 300 decisions reproduced identically, p95 latency 5.5 ms, and a candidate policy simulated on the log before any release.

**[Tableau de bord](https://freedat.github.io/MyProjects/moteur-decision-credit/docs/)**

## Résultats

Recalculés à chaque exécution du workflow sur PostgreSQL (voir `outputs/carte_modele.json` et `outputs/simulation.json`).

| Mesure | Valeur |
|---|---:|
| AUC sur l'échantillon test (300 demandes) | **0,787** (Gini 0,57, KS 0,49) |
| AUC en validation croisée à 5 plis (apprentissage) | 0,800 ± 0,022 |
| Score de Brier (test) | 0,164 |
| Variables dans la grille | 13 (emploi, crédits déjà dans la banque et ancienneté dans le logement retirés, coefficient négatif une fois les autres présentes) |
| Décisions rejouées à l'identique, sur PostgreSQL | **300 sur 300** |
| Latence d'un appel complet (validation, calcul, écriture en base) | p50 4,2 ms, p95 5,5 ms ; calcul seul 0,2 ms |

**Politique en service contre politique candidate**, sur les 300 demandes test dont on connaît l'issue réelle :

| | v1 (en service) | v2 (candidate) |
|---|---:|---:|
| Accords | 39,7 % | 42,0 % |
| Défaut parmi les accordés | 10,1 % | 10,3 % |
| Mauvais payeurs acceptés / bons payeurs non accordés | 12 / 103 | 13 / 97 |
| Coût (5 par mauvais accepté, 1 par bon non accordé) | 163 | 162 |

La v2 accorde 2,3 points de plus pour un coût identique : 25 décisions sur 300 basculent (16 études deviennent des accords, 9 accords passent en étude à cause des règles de montant et de durée plus strictes). L'écart de coût, un point sur 300 demandes, est dans le bruit : la simulation conseille de **ne pas basculer sur cette seule base** et de tester la v2 sur un volume plus grand. C'est exactement la question à laquelle `POST /simulations` doit répondre avant une mise en production.

## Ce que fait le service

| Route | Rôle | Détail |
|---|---|---|
| `POST /decisions` | decision | Score, probabilité de défaut, issue (accord, étude, refus), motifs, règles déclenchées, versions utilisées ; journalisé |
| `GET /decisions/{id}`, `GET /decisions` | audit | Lecture et filtrage du journal (issue, référence client) |
| `POST /decisions/{id}/rejeu` | audit | `memes_artefacts` : recalcul avec la grille et la politique d'origine relues dans la base, preuve de reproductibilité ; `artefacts_actuels` : impact des versions en service |
| `POST /simulations` | audit | Rejoue le journal avec une politique candidate : matrice de bascule et règles déclenchées, avant toute mise en production |
| `GET /statistiques`, `GET /artefacts`, `GET /sante` | audit | Volumes, latences, rejeux ; versions enregistrées ; état |

- **Explicable par construction** : le score est la somme des points affichés par la grille ; les motifs sont les variables qui retirent le plus de points par rapport à leur meilleure modalité (codes motifs, comme pour une lettre de refus).
- **Règles métier hors du code** : la politique est un fichier YAML (seuils de probabilité de défaut, règles bloquantes ou de mise en étude, conditions combinées). La règle la plus sévère l'emporte et toutes sont tracées.
- **Rejouable** : la décision est une fonction pure de la demande, de la grille et de la politique ; les artefacts sont stockés dans la base sous leur empreinte SHA-256 et le journal est en ajout seul.
- **Sécurité** : deux clés d'API (décider, auditer) comparées en temps constant, validation stricte des entrées (Pydantic), politique candidate limitée au dossier `politiques/`, image Docker sans root.
- **Variables exclues** : l'âge, le sexe (mêlé à la situation familiale dans le jeu d'origine), la nationalité et le téléphone ne sont pas dans le score ; l'âge sert seulement à la règle de majorité et, avec le sexe, au suivi d'équité.

## Le modèle

Jeu **Statlog German Credit** (UCI) : 1 000 demandes réelles, 30 % de mauvais payeurs, publié avec une matrice de coûts (accepter un mauvais payeur coûte 5 fois plus que refuser un bon). Découpage stratifié 70/30 ; classes par variable (modalités rares regroupées, quantiles pour les montants et durées) ; poids de l'évidence (WoE) ; régression logistique, variables à coefficient négatif retirées ; conversion en points (600 points pour une cote de 50 bons pour 1 mauvais, 20 points pour doubler la cote). Mesures sur l'échantillon test : AUC, Gini, KS, Brier, calibration par quintile, validation croisée à 5 plis, taux d'accord par âge et par sexe.

La politique v1 accorde tant que la probabilité de défaut reste sous 1/6, seuil qui égalise les coûts de la matrice (5 × p = 1 − p). La politique v2, candidate, relâche ce seuil à 20 % et durcit les règles de montant et de durée : la simulation dit, sur des issues réelles connues, si l'échange vaut le coup.

## Organisation

| Dossier | Contenu |
|---|---|
| `moteur/` | `api.py` (routes), `decision.py` (fonction de décision pure), `scorecard.py` (grille, motifs), `politique.py` (règles), `db.py` (modèle SQLAlchemy 2), `schemas.py` (Pydantic), `variables.py` |
| `migrations/` | Migrations Alembic (schéma initial : artefacts, décisions, rejeux) |
| `politiques/` | Politiques v1 (en service) et v2 (candidate) |
| `artefacts/` | Grille de score produite par `src/entrainer.py` |
| `src/` | `entrainer.py` (grille et carte du modèle), `simuler.py` (300 demandes test via l'API, rejeux, politique candidate) |
| `tests/` | 14 tests : modèle (performance, exclusion des variables sensibles, apprentissage reproductible, échelle de points), politique, API (droits, validation, explicabilité, règles, rejeu, simulation, journal) ; en CI contre PostgreSQL migré par Alembic |

```bash
docker compose up --build            # PostgreSQL + API sur http://localhost:8000/docs
# ou, sans Docker :
pip install -r requirements.txt
python src/entrainer.py
alembic upgrade head                 # SQLite par défaut, BASE_URL pour PostgreSQL
uvicorn moteur.api:app
curl -X POST localhost:8000/decisions -H "X-Cle-API: cle-decision-locale" -H "Content-Type: application/json" \
     -d @exemple.json
pytest -q
```

## Limites

- 1 000 demandes allemandes des années 1990 : le jeu sert à démontrer la chaîne complète, pas à calibrer un crédit d'aujourd'hui.
- Les clés d'API par défaut sont des valeurs locales : en production, elles viennent de variables d'environnement (`CLE_DECISION`, `CLE_AUDIT`) gérées par un coffre de secrets.
- Les mises en étude sont comptées comme non accordées dans le calcul de coût ; une partie serait accordée après examen.
- Le suivi d'équité est descriptif : sur 300 demandes test, les écarts entre groupes sont soumis à un fort bruit d'échantillonnage.

Sources : [Statlog (German Credit Data), UCI Machine Learning Repository](https://archive.ics.uci.edu/dataset/144/statlog+german+credit+data) ; FastAPI, SQLAlchemy, Alembic, PostgreSQL, scikit-learn.

---
© 2025-2026 Linda Ben Rais. Tous droits réservés : consultation libre, aucune réutilisation sans accord écrit (voir [LICENSE](../LICENSE)).
