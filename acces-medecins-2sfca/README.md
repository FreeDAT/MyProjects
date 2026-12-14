# Déserts médicaux : l'accès aux médecins généralistes, commune par commune

Indicateur d'accessibilité aux médecins généralistes libéraux pour les 34 900 communes et arrondissements de France, calculé par la méthode **E2SFCA** (Enhanced Two-Step Floating Catchment Area), la famille de méthodes utilisée par la DREES pour son indicateur APL.

**[Carte interactive](https://freedat.github.io/MyProjects/acces-medecins-2sfca/docs/)** : carte par département, recherche de commune, fiche détaillée, classement des départements.

## Pourquoi pas simplement « médecins / habitants » ?

Parce que les patients consultent au-delà de leur commune. Sur les **26 016 communes sans aucun médecin**, **10 577 sont en réalité bien desservies** par les communes voisines. À l'inverse, **653 communes ont des médecins mais restent très sous-dotées** : leurs médecins sont partagés avec une large population alentour. Un ratio communal classerait mal ces deux groupes.

La méthode E2SFCA procède en deux étapes :

1. chaque lieu d'exercice reçoit un ratio *médecins / population qui peut y accéder* (communes à moins de 20 km, pondérées selon la distance) ;
2. chaque commune additionne les ratios des lieux qu'elle peut atteindre, avec les mêmes poids.

Poids : 1 jusqu'à 5 km, 0,68 jusqu'à 10 km, 0,22 jusqu'à 20 km, 0 au-delà. Le résultat s'exprime en médecins pour 10 000 habitants. Sa moyenne pondérée par la population est égale à la densité nationale (9,0) : l'indicateur redistribue l'offre selon la géographie, il ne la crée pas. Cette propriété est vérifiée par un test.

## Résultats

- **61 213 lieux d'exercice** de médecins généralistes libéraux pour 68,1 millions d'habitants, soit **9,0 pour 10 000 habitants**.
- **4,1 millions d'habitants (5,9 %)** vivent dans une commune très sous-dotée (moins de la moitié de la densité nationale accessible), et 15,8 millions (23 %) dans une commune sous-dotée (entre 50 et 75 %).
- 162 573 habitants vivent à plus de 10 km du médecin le plus proche.

| Départements les moins bien dotés | Médecins / 10 000 | Population très sous-dotée |
|---|---|---|
| Guyane (973) | 3,7 | 57 % |
| Essonne (91) | 5,1 | 28 % |
| Eure-et-Loir (28) | 5,1 | 45 % |
| Eure (27) | 5,4 | 23 % |
| Yvelines (78) | 5,4 | 15 % |

Les mieux dotés sont les Hautes-Alpes et les Alpes-Maritimes (13,8), la Gironde et la Savoie (13,2), puis les Bouches-du-Rhône (12,8).

Le désert médical n'est pas seulement rural : parmi les villes de plus de 20 000 habitants, les moins bien dotées après Saint-Laurent-du-Maroni (2,7) sont en grande couronne parisienne, comme Goussainville (4,0), Étampes (4,0), Les Ulis (4,1) ou Cergy (4,4).

## Validation contre l'indicateur officiel de la DREES

Un indicateur maison ne vaut que s'il est confronté à une référence. Je l'ai comparé à l'**APL 2024 de la DREES** (accessibilité potentielle localisée), qui tient compte de l'activité réelle des médecins, des besoins de soins selon l'âge et des temps de trajet en voiture. Corrélation de rang (Spearman) sur 34 890 communes :

| Indicateur | Toutes communes | Communes de 2 000 hab. et plus | Communes sous-dotées retrouvées* |
|---|---:|---:|---:|
| Densité dans la commune (médecins / habitants) | 0,27 | 0,30 | 39 % |
| E2SFCA à vol d'oiseau | 0,58 | 0,70 | 59 % |
| E2SFCA, demande pondérée par l'âge | **0,59** | **0,70** | 58 % |

\* Part de la population sous-dotée selon l'APL (≤ 2,5 consultations par an et par habitant, soit 18 % des habitants) que l'indicateur classe aussi parmi les 18 % les moins bien desservis.

- Le ratio naïf, qu'on voit partout, **est un mauvais indicateur** : il ignore que les patients consultent hors de leur commune.
- Pondérer la demande par l'âge (population standardisée publiée par la DREES) n'apporte presque rien.
- Les plus forts désaccords concernent la petite couronne parisienne (Cachan, Villejuif, L'Haÿ-les-Roses) : à vol d'oiseau, l'offre parisienne paraît toute proche, alors que l'APL tient compte des temps de trajet et de l'activité réelle des médecins.

## Vol d'oiseau ou temps de trajet ? Test sur la région PACA

J'ai calculé les **temps de trajet réels en voiture** avec un serveur d'itinéraires OSRM construit sur les routes OpenStreetMap de Provence-Alpes-Côte d'Azur (120 000 trajets commune → lieu de soins), puis refait l'E2SFCA en minutes : poids 1 jusqu'à 10 min, 0,66 jusqu'à 15 min, 0,33 jusqu'à 20 min.

| Zone (communes hors bordure de région) | Vol d'oiseau | Temps de trajet |
|---|---:|---:|
| **PACA (799 communes)** | 0,60 | **0,79** |
| Hautes-Alpes | 0,51 | 0,82 |
| Alpes-de-Haute-Provence | 0,63 | 0,82 |
| Alpes-Maritimes | 0,54 | 0,79 |
| Vaucluse | 0,58 | 0,78 |
| Bouches-du-Rhône | 0,59 | 0,67 |
| Var | 0,41 | 0,65 |

Le temps de trajet **fait passer la concordance avec l'APL de 0,60 à 0,79**, et le gain est le plus fort en montagne : dans les Hautes-Alpes, un kilomètre à vol d'oiseau représente en médiane plus de 2 minutes de route.

## Pipeline

| Étape | Fichier | Détail |
|---|---|---|
| Données | `src/telecharger.py` | BPE 2025 (format Parquet, tous les équipements géolocalisés de France) : médecins généralistes (type D265) et centre de chaque commune ; population du comparateur de territoires (arrondissements pour Paris, Lyon et Marseille) |
| Calcul | `src/acces.py` | Offre regroupée sur une grille de 500 m, recherche des voisins par arbre k-d (`scipy.spatial.cKDTree`), calcul vectorisé des deux étapes avec `numpy.bincount` |
| Restitution | `docs/index.html` | Carte sur canvas (35 000 communes), fiche commune, tableau des départements triable |
| Validation | `src/apl.py`, `src/validation.py` | Lecture du fichier Excel de la DREES (repérage automatique de l'onglet le plus récent et des colonnes), comparaison des classements |
| Temps de trajet | `src/routier.py` | Serveur OSRM en Docker dans le CI, matrices de temps de trajet, E2SFCA en minutes |
| Qualité | `tests/` | 14 tests : poids, projection, cas d'école, conservation de l'offre, agrégation des arrondissements, lecture de l'APL |
| Automatisation | `.github/workflows/acces-medecins-2sfca.yml` | Téléchargement, calcul et publication des résultats à chaque modification |

Sorties : `outputs/communes_acces.csv.gz` (une ligne par commune), `outputs/departements.csv`, `outputs/resume.json`.

```bash
pip install -r requirements.txt
python src/telecharger.py    # télécharge les fichiers INSEE
python src/acces.py
pytest -q
```

## Limites

- La carte nationale reste à vol d'oiseau : le calcul routier a été fait sur une région, car un serveur d'itinéraires pour toute la France dépasse la mémoire des machines du CI.
- Chaque lieu d'exercice compte pour un médecin, quel que soit son temps de travail : c'est la principale différence restante avec l'APL, qui compte les consultations réellement réalisées.
- Mayotte n'est pas couverte par les sources utilisées.

Sources : DREES, [Accessibilité potentielle localisée 2024](https://data.drees.solidarites-sante.gouv.fr/explore/dataset/530_l-accessibilite-potentielle-localisee-apl/information/) ; contributeurs OpenStreetMap (Geofabrik) ; INSEE, [Base permanente des équipements 2025](https://www.insee.fr/fr/statistiques/8217525) et [comparateur de territoires](https://www.insee.fr/fr/statistiques/2521169) ; positions des communes : ventes DVF, Etalab.

---
© 2025-2026 Linda Ben Rais. Tous droits réservés : consultation libre, aucune réutilisation sans accord écrit (voir [LICENSE](../LICENSE)).
