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

## Pipeline

| Étape | Fichier | Détail |
|---|---|---|
| Données | `src/telecharger.py` | BPE 2025 (format Parquet, tous les équipements géolocalisés de France) : médecins généralistes (type D265) et centre de chaque commune ; population du comparateur de territoires (arrondissements pour Paris, Lyon et Marseille) |
| Calcul | `src/acces.py` | Offre regroupée sur une grille de 500 m, recherche des voisins par arbre k-d (`scipy.spatial.cKDTree`), calcul vectorisé des deux étapes avec `numpy.bincount` |
| Restitution | `docs/index.html` | Carte sur canvas (35 000 communes), fiche commune, tableau des départements triable |
| Qualité | `tests/test_acces.py` | 7 tests : poids, projection, cas d'école, conservation de l'offre, niveaux |
| Automatisation | `.github/workflows/acces-medecins-2sfca.yml` | Téléchargement, calcul et publication des résultats à chaque modification |

Sorties : `outputs/communes_acces.csv.gz` (une ligne par commune), `outputs/departements.csv`, `outputs/resume.json`.

```bash
pip install -r requirements.txt
python src/telecharger.py    # télécharge les fichiers INSEE
python src/acces.py
pytest -q
```

## Limites

- Les distances sont à vol d'oiseau entre centres de communes ; un calcul en temps de trajet routier serait plus fidèle en montagne.
- Chaque lieu d'exercice compte pour un médecin, quel que soit son temps de travail ; l'APL de la DREES pondère par l'activité réelle et par les besoins de soins selon l'âge.
- Mayotte n'est pas couverte par les sources utilisées.

Sources : INSEE, [Base permanente des équipements 2025](https://www.insee.fr/fr/statistiques/8217525) et [comparateur de territoires](https://www.insee.fr/fr/statistiques/2521169) ; positions des communes : ventes DVF, Etalab.
