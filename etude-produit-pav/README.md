# Étude de cas produit : piloter un parc de points d'apport volontaire

Une démarche complète de product management pour un outil destiné aux collectivités qui gèrent des colonnes de tri (verre, emballages, papiers, biodéchets) : problème, marché, utilisateurs, valeur, arbre de métriques, hypothèses risquées et tests, priorisation RICE, MVP (récits utilisateur, critères d'acceptation, modèle de données), prototype interactif et plan de lancement.

> **In English.** A full product management case for a tool that helps local authorities run their recycling drop-off points: problem, market, users, value, metric tree, risky hypotheses with tests, RICE prioritisation, MVP and a working prototype. Market size and value come from real data (ADEME surveys, a simulation of glass collection in Paris), not intuition; user needs are stated as hypotheses to validate.

**[Lire l'étude de cas](https://freedat.github.io/MyProjects/etude-produit-pav/docs/)**

## Ce qui la distingue

- **Chiffrée avec des données réelles, pas des intuitions** : la taille du marché et l'écart de performance entre collectivités viennent des enquêtes de l'ADEME traitées dans [dechets-collectivites-ademe](../dechets-collectivites-ademe/) ; la valeur pour l'exploitant vient de la simulation de huit semaines de collecte du verre à Paris dans [collecte-verre-paris](../collecte-verre-paris/). Les chiffres sont recalculés par `src/analyse.py`.
- **Honnête sur ce qui reste à prouver** : aucun entretien n'est inventé. Les besoins des utilisateurs sont présentés comme des hypothèses, chacune avec le test le moins cher et le critère de réussite qui la valideraient.
- **Une décision produit tirée des données** : la simulation montre que la valeur vient surtout de savoir *quand* vider, pas d'optimiser le trajet ; d'où un MVP qui démarre avec une prévision de remplissage sans capteur et laisse l'optimisation des trajets aux logiciels existants.
- **Un prototype qui fonctionne** : la vue du chef d'exploitation sur les 1 277 points de collecte du verre de Paris, avec la liste des points à vider demain (remplissage simulé, signalé comme tel).

## Contenu

| Section | Ce qu'on y trouve |
|---|---|
| Problème | Coûts des jours fixes, débordements, contexte réglementaire (tri à la source des biodéchets depuis 2024, extension des consignes de tri, objectif 2030) |
| Marché | Collectivités par taille, verre collecté par typologie, potentiel si chaque collectivité atteignait la médiane ou le quartile supérieur de ses pairs |
| Utilisateurs | Cinq rôles, besoins et irritants, présentés comme hypothèses |
| Valeur | Jours fixes, fréquence adaptée, collecte à la demande : vidages, heures, débordements |
| Métriques | Métrique nord (tonnes par heure de camion à débordement inférieur à 1 %), arbre, adoption, garde-fous |
| Hypothèses | Six hypothèses risquées, test et critère de réussite |
| Priorités | RICE sur neuf fonctionnalités, hypothèses d'estimation explicites |
| MVP | Objectif, récits utilisateur avec critères d'acceptation, hors périmètre, modèle de données, exigences non fonctionnelles |
| Prototype | Carte du parc, remplissage prévu, liste de vidage, fiche d'un point |
| Lancement | Phases, critères de passage, risques (achat public, collecte déléguée, conduite du changement) |

```bash
python src/analyse.py   # relit les sorties des deux projets sources
pytest -q
```

---
© 2025-2026 Linda Ben Rais. Tous droits réservés : consultation libre, aucune réutilisation sans accord écrit (voir [LICENSE](../LICENSE)).
