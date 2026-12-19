# Pilotage d'un portefeuille de projets : les grands projets numériques de l'État

Ce que fait un **PMO** (Project Management Office), appliqué à un vrai portefeuille : **163 grands projets numériques de l'État**, suivis sur les **22 éditions** du Panorama publié par la DINUM de novembre 2016 à décembre 2025. Chaque projet est comparé à sa première estimation publiée : dérive de coût, glissement de la fin prévue, météo vert-orange-rouge, revue de portefeuille d'une édition à l'autre, signal d'alerte précoce et provision à prévoir pour les prochains projets. Une boîte à outils complète la démonstration : chemin critique d'un planning GanttProject et indicateurs de valeur acquise.

> **In English.** What a PMO does, on a real portfolio: 163 French government IT projects tracked over the 22 editions of the DINUM Panorama (2016-2025). Project referential (196 published names mapped to 163 projects), cost and schedule drift against each project's first published estimate, RAG status, portfolio review between editions, early-warning signal and reference class forecasting for contingency. 74% of projects saw their cost revised upwards; median overrun +13%, one in five above +49%; median schedule slip 12 months. Toolkit: critical path from a GanttProject file, earned value indicators, and an Excel steering report driven by formulas, with a Power Query script and a VBA macro. [Read the full case study in English](CASE_STUDY.md).

**[Tableau de bord](https://freedat.github.io/MyProjects/pilotage-portefeuille-projets/docs/)** · **[Full case study in English](CASE_STUDY.md)**

## Résultats

Classe de référence : 87 projets suivis au moins deux ans, hors changements de périmètre.

- **74 % des projets ont vu leur coût estimé revu à la hausse**, 16 % à la baisse. Sur l'ensemble des éditions, le Panorama publie 277 révisions à la hausse pour 129 à la baisse.
- **Dérive médiane du coût : +13 %. Un projet sur cinq dépasse +49 %**, un sur dix +90 %. 39 % des projets finissent à plus de +20 %.
- **La fin prévue recule de 12 mois en médiane**, de plus de 25 mois pour un projet sur cinq.
- Au total, ces 87 projets sont passés de **3,5 à 4,4 milliards d'euros estimés (+26 %)**.
- **Météo de décembre 2025** : sur 59 projets en cours (4,5 Md€), **28 en rouge**, 11 en orange, 20 en vert.
- **Alerte précoce** : parmi les projets suivis au moins trois ans, ceux qui dérivent de plus de 5 % dès leur première année finissent à plus de +20 % dans **79 % des cas**, contre 50 % pour les autres (dérive finale médiane +66 % contre +17 %). L'écart va dans le sens attendu mais repose sur 48 projets (test exact de Fisher, p = 0,06) : c'est un signal de revue, pas une loi.
- **Provision par classe de référence** : pour tenir le budget dans 4 cas sur 5, une estimation initiale doit être majorée d'environ **49 %** (P80) ; une majoration de 13 % ne suffit qu'une fois sur deux.
- **Revue de décembre 2025** : 24 coûts revus, 17 fins prévues décalées de plus d'un mois, 10 entrées et 4 sorties. Paysage passe de 59,7 à 75,8 M€ et recule de 34 mois ; NexSIS change de périmètre (77 → 236 M€).

## Ce que le projet montre

| Pratique PMO | Réalisation | Fichier |
| --- | --- | --- |
| Référentiel projets | 196 libellés publiés ramenés à 163 projets (« PIB Mistral », « Mistr@l » et « Mistral » sont un même projet), règles écrites et testées | `referentiel/alias_projets.yml` |
| Planning de référence | Première estimation publiée de chaque projet (coût, fin prévue = début + durée) | `pipeline/analyser.py` |
| Changements de périmètre | Repérés à la main (SI Samu, INPT, NexSIS, RRF, NED) et automatiquement (coût multiplié ou divisé par plus de 2,5 d'une édition à l'autre), exclus des statistiques de dérive | `pipeline/analyser.py` |
| Météo projet | Seuils coût et délai paramétrables, statut global le plus dégradé, « gris » si la donnée manque | `pmo/meteo.py` |
| Revue de portefeuille | Entrées, sorties, coûts revus et glissements entre les deux dernières éditions | `outputs/revue_derniere_edition.json` |
| Alerte précoce | Dérive la première année contre dérive finale, test exact de Fisher | `pipeline/analyser.py` |
| Estimation par classe de référence | Distribution des dérives observées, provision P50, P80, P90 ; calculateur dans le tableau de bord | `docs/index.html` |
| Chemin critique | Lecture d'un fichier GanttProject (.gan), méthode CPM, liens fin-début, début-début, fin-fin, début-fin avec décalages, détection des boucles | `pmo/planning.py` |
| Valeur acquise | PV, EV, AC, SPI, CPI, estimation à terminaison, TCPI | `pmo/valeur_acquise.py` |
| Livrable de comité sous Excel | Classeur généré à chaque exécution : synthèse, météo et dérives **en formules** (changer un seuil dans « Paramètres » recalcule tout), mise en forme conditionnelle, tableau filtrable, graphique, revue de l'édition | [`outputs/tableau_de_bord_portefeuille.xlsx`](outputs/tableau_de_bord_portefeuille.xlsx), `pmo/excel.py` |
| Power Query et VBA | Requête Power Query qui charge la liste publiée et calcule la météo avec les seuils du classeur ; macro VBA qui actualise, contrôle les projets sans donnée et exporte le PDF du comité | `excel/charger_portefeuille.pq`, `excel/MiseAJourPortefeuille.bas` |

Le planning `exemple/planning_deploiement_logiciel.gan` est **illustratif et fictif** (déploiement d'un logiciel métier, 83 jours ouvrés) : il sert à démontrer les calculs, pas à décrire un projet réel.

## Méthode

1. **Données** : les 22 éditions du Panorama (tableur de chaque édition, Licence Ouverte), conservées dans `sources/`. Champs utilisés : projet, ministère, début, durée prévisionnelle, coût estimé, phase.
2. **Nettoyage** : dates de début publiées sous cinq formats (« janvier 20 », « 01/12/2014 », dates Excel…), coûts à virgule décimale ou en texte (« En cadrage »), phases harmonisées. Les projets dont les chiffres ne sont « volontairement pas publiés » (appel d'offres ou trajectoire en révision) restent sans valeur, jamais à zéro.
3. **Référence et dérive** : référence = première estimation publiée ; dérive = dernière estimation publiée / référence − 1 ; glissement = fin prévue actuelle − fin prévue de référence.
4. **Classe de référence** : projets suivis au moins deux ans, hors changements de périmètre (7 projets exclus : INPT, NED, NexSIS, PC STORM, PROJAE – AXONE, RRF, SI SAMU).

## Limites

- La référence est la **première estimation publiée**, pas forcément la toute première estimation du projet : un projet entré dans le Panorama après une première dérive paraît plus sage qu'il ne l'est.
- Pour les projets encore en cours, la dérive mesurée est un **minimum** : elle peut encore augmenter.
- Le Panorama ne publie ni l'avancement ni les dépenses réelles : la valeur acquise ne peut pas être calculée sur ces projets, d'où l'exemple illustratif.
- Le rattachement des libellés est une décision humaine, documentée projet par projet dans le référentiel ; un rattachement discutable se corrige en une ligne.

## Lancer le projet

```bash
pip install -r requirements.txt
python -m pipeline.telecharger   # les 22 éditions depuis data.gouv.fr
python -m pipeline.preparer      # panel projet x édition, référentiel
python -m pipeline.analyser      # dérives, météo, revue, alerte, provision, planning
pytest -q
```

Tout s'exécute dans GitHub Actions à chaque modification, qui publie les résultats et le tableau de bord.

## Stack

Python (pandas, SciPy, openpyxl) · Excel (formules, mise en forme conditionnelle), Power Query, VBA · gestion de portefeuille (météo, revue, classe de référence) · planification (CPM, GanttProject) · valeur acquise (EVM) · pytest · GitHub Actions · HTML/JavaScript

## Données

[Panorama des grands projets numériques de l'État](https://www.data.gouv.fr/datasets/panorama-des-grands-projets-numeriques-de-letat), DINUM, Licence Ouverte.

---
© 2025-2026 Linda Ben Rais. Tous droits réservés : consultation libre, aucune réutilisation sans accord écrit (voir [LICENSE](../LICENSE)).
