# Survie des entreprises françaises : qui tient 3 ans, 5 ans, 10 ans ?

Le répertoire Sirene de l'Insee recense toutes les entreprises françaises, avec leur date de création et, quand elles ont cessé, leur date de cessation. Ce projet lit **le stock complet : 30,4 millions d'unités légales et 44,7 millions d'établissements, soit 75 millions de lignes et 3 Go de Parquet**, avec DuckDB, en moins de 10 secondes une fois les fichiers téléchargés. Il calcule la survie à 1, 3, 5 et 10 ans par année de création, forme juridique, secteur et département.

**[Tableau de bord](https://freedat.github.io/MyProjects/survie-entreprises/docs/)**

## Résultats

Extraction du 1er décembre 2026. Une cohorte n'est retenue pour un horizon que si elle est entièrement suivie : la survie à 3 ans s'arrête à la cohorte 2022, à 5 ans à 2020, à 10 ans à 2015.

### Une société sur deux passe le cap des 10 ans

| Part encore inscrite au répertoire | 1 an | 3 ans | 5 ans | 10 ans |
|---|---:|---:|---:|---:|
| Sociétés commerciales créées en 2005 | 98,3 % | 92,3 % | 86,5 % | 76,0 % |
| Sociétés commerciales créées en 2015 | 98,6 % | 90,1 % | 78,9 % | **56,4 %** |
| Sociétés commerciales créées en 2022 | 98,0 % | **87,5 %** | | |
| Entrepreneurs individuels créés en 2005 | 91,6 % | 83,4 % | 79,0 % | 70,5 % |
| Entrepreneurs individuels créés en 2015 | 89,7 % | 78,0 % | 72,0 % | 57,7 % |
| Entrepreneurs individuels créés en 2022 | 90,6 % | **65,4 %** | | |

- Les créations d'entrepreneurs individuels ont plus que triplé : 208 000 en 2005, 406 000 en 2009 avec l'arrivée de l'auto-entrepreneur, 750 000 en 2025. Les sociétés commerciales sont passées de 156 000 à 311 000 par an.
- Un entrepreneur individuel (micro-entrepreneurs compris) sur trois créé en 2022 a cessé avant ses 3 ans.
- La cohorte 2020 des entrepreneurs individuels paraît survivre mieux à 3 ans (83 %) puis chute à 5 ans (59 %) : les cessations d'entrepreneurs individuels enregistrées ont bondi en 2023 et 2024 (482 000 puis 664 000, contre 273 000 en 2022), un rattrapage administratif plus qu'une vague de faillites.

### Contrôle : le répertoire surestime la survie, de moins en moins

Le répertoire ne connaît une cessation que lorsqu'elle est déclarée ou prononcée : une société en sommeil reste inscrite. L'enquête Sine de l'Insee, elle, interroge les entreprises et mesure leur activité réelle.

| Sociétés encore là 5 ans après leur création | Répertoire Sirene (inscrites) | Insee, enquête Sine (actives) | Écart |
|---|---:|---:|---:|
| Créées en 2014 | 80,2 % | 67 % | 13 points |
| Créées en 2018 | 79,4 % | 70,6 % | 9 points |

L'écart se réduit : la baisse apparente de la survie au répertoire depuis 2005 vient en bonne partie d'un répertoire mieux nettoyé (les cessations de sociétés enregistrées sont passées de 43 000 en 2005 à 201 000 en 2025), alors que l'enquête de l'Insee montre une pérennité réelle en hausse. Les deux mesures ne portent pas tout à fait sur le même champ (sociétés commerciales ici, toutes sociétés hors agriculture créées au premier semestre pour l'Insee).

### Les secteurs : l'informatique et le commerce en bas, la santé et la finance en haut

| Survie à 3 ans des sociétés commerciales, cohortes 2015 à 2022 | Créations | Survie |
|---|---:|---:|
| Information et communication | 104 336 | **84,9 %** |
| Commerce | 331 509 | 86,2 % |
| Enseignement | 33 301 | 86,5 % |
| Hébergement et restauration | 181 674 | 90,5 % |
| Santé et action sociale | 30 301 | 94,8 % |
| Finance et assurance | 131 611 | 95,2 % |
| Énergie | 13 880 | **97,6 %** |

La restauration, réputée fragile, est dans la moyenne pour les sociétés. Chez les entrepreneurs individuels, le transport (VTC et livreurs compris) a la survie la plus faible : **61 % à 3 ans**, contre 89 % dans l'immobilier.

### L'effet territoire : à secteur égal, l'Île-de-France survit moins bien

Pour chaque département, la survie à 3 ans observée est comparée à celle qu'il aurait si chacune de ses créations survivait au taux national de sa cohorte et de son secteur (standardisation indirecte, cohortes 2015 à 2022, métropole).

| Sociétés commerciales | Écart à secteur égal |
|---|---:|
| Seine-Saint-Denis (93) | **−6,1 points** |
| Paris (75) | −3,4 points |
| Seine-et-Marne (77) | −2,7 points |
| Côtes-d'Armor (22) | +5,2 points |
| Corse-du-Sud (2A) | **+5,5 points** |

Chez les entrepreneurs individuels, la Seine-Saint-Denis est aussi la plus basse (−3,5 points), suivie des Hauts-de-Seine, du Val-de-Marne, du Nord et des Bouches-du-Rhône.

Les départements d'outre-mer sont exclus de la carte : leur survie à 3 ans au répertoire (96,5 % contre 89,0 % en métropole) dit surtout que les cessations y sont peu enregistrées.

## Méthode

| Étape | Fichier | Détail |
|---|---|---|
| Données | `src/donnees.py` | Derniers fichiers stock Parquet trouvés par l'API de data.gouv.fr, lus par DuckDB ; département de l'établissement siège ; date de cessation = début de la période où l'unité est cessée ; unités purgées écartées ; agrégats par cohorte, forme, secteur et département |
| Analyses | `src/analyses.py` | Survie à 1, 3, 5 et 10 ans des cohortes entièrement suivies, à partir de 2005 (avant, le répertoire a perdu les unités cessées anciennes et la survie paraît proche de 100 %) ; survie par secteur ; effet territoire par standardisation indirecte avec intervalle binomial ; comparaison avec l'enquête Sine |
| Restitution | `docs/index.html` | Courbes de survie par cohorte, survie par secteur, carte de l'effet territoire, contrôle, créations et cessations par mois |
| Qualité | `tests/` | 3 tests : dates de cessation et département du siège sur un petit répertoire fictif, cohortes entièrement suivies, effet territoire nul quand seuls les secteurs diffèrent |

```bash
pip install -r requirements.txt
python src/donnees.py      # 3 Go téléchargés
python src/analyses.py
pytest -q
```

Le workflow `.github/workflows/survie-entreprises.yml` tourne chaque mois, après la mise à jour du stock Sirene.

## Limites

- Survie administrative : une entreprise en sommeil reste inscrite tant qu'elle n'est pas radiée, et les radiations arrivent avec retard (deux ans sans chiffre d'affaires pour un micro-entrepreneur).
- La cessation ne dit pas pourquoi l'entreprise disparaît : faillite, départ à la retraite, cession ou simple changement de statut se ressemblent dans le répertoire.
- Le département est celui du siège actuel : une entreprise qui a déménagé est comptée là où elle est aujourd'hui.

Données : Insee, base Sirene des entreprises et de leurs établissements, Licence Ouverte 2.0. Enquête Sine : Insee Première n° 2070 (2025) et Insee Références, Les entreprises en France, 2021.

---
© 2025-2026 Linda Ben Rais. Tous droits réservés : consultation libre, aucune réutilisation sans accord écrit (voir [LICENSE](../LICENSE)).
