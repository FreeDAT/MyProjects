# Prix à la pompe : montent-ils plus vite qu'ils ne baissent ?

Quand le pétrole monte, les automobilistes ont l'impression que les prix à la pompe suivent tout de suite ; quand il baisse, que la baisse se fait attendre. Les économistes appellent cela l'effet « fusée et plume ». Ce projet le mesure sur **chaque changement de prix de chaque station-service de France** de janvier 2023 à décembre 2026 (plus de 10 millions de changements, environ 15 000 stations), comparé au prix de gros du gazole et de l'essence.

**[Tableau de bord](https://freedat.github.io/MyProjects/prix-carburants-asymetrie/docs/)**

## Résultats

Pour une variation de 1 centime du coût de gros, combien de centimes à la pompe, et en combien de jours ? (prix médian des stations, hors TVA, 1 397 jours)

| | Gazole : hausse | Gazole : baisse | SP95-E10 : hausse | SP95-E10 : baisse |
|---|---:|---:|---:|---:|
| Moitié de la variation répercutée en | **5 jours** | **7 jours** | 6 jours | 7 jours |
| Part répercutée après 7 jours | 64 % | 59 % | 46 % | 38 % |
| Part répercutée après 42 jours | 95 % | 100 % | 73 % | 70 % |

- **Les hausses arrivent un peu plus vite que les baisses**, mais l'écart est faible et, pour l'ensemble des stations, il n'est significatif à aucun horizon (intervalles de confiance de Newey-West, qui tiennent compte de l'autocorrélation des séries). À long terme, les baisses sont répercutées autant que les hausses.
- **Ce que coûte la lenteur des baisses** : en rejouant chaque baisse du coût de gros au rythme des hausses, le prix payé aurait été inférieur de **0,8 centime par litre de gazole en moyenne** (jusqu'à 6,4 centimes dans les semaines qui suivent les fortes baisses), et de 0,3 centime pour le SP95-E10. Pour un plein de 50 litres, c'est environ 40 centimes : l'effet existe, il est loin des écarts que l'on prête souvent aux distributeurs.
- **Le seul cas net : l'essence sur autoroute.** Demi-vie de 4 jours pour une hausse et de 11 jours pour une baisse, différence significative entre le 3e et le 7e jour. Les stations d'autoroute répercutent aussi plus lentement dans les deux sens (44 % d'une hausse de gazole après 7 jours, contre 63 à 68 % ailleurs).
- **La concurrence accélère la transmission** : avec au moins 5 concurrentes à moins de 3 km, la moitié d'une hausse de gazole est répercutée en 4 jours et celle d'une baisse en 6, contre 5 et 7 jours pour les stations sans concurrente.
- **Le choix du coût de référence compte** : avec le Brent au lieu du prix de gros du carburant, l'asymétrie du gazole paraît plus forte (3,4 c€/L) et celle de l'essence change de signe. Le prix du pétrole brut mélange le coût du carburant et la marge de raffinage, qui varie beaucoup : le prix de gros du produit est la bonne référence.
- La **marge brute** (prix hors TVA moins coût de gros, taxes fixes comprises) reste stable autour de 80 c€/L de 2023 à 2025, puis devient beaucoup plus volatile en 2026, avec un pic à 106 c€/L au printemps.

## Méthode

| Étape | Fichier | Détail |
|---|---|---|
| Données | `src/donnees.py` | Archives annuelles de prix-carburants.gouv.fr (XML lu en flux), prix journalier de chaque station (dernier prix connu, abandonné au-delà de 7 jours sans mise à jour), prix médian par jour et par groupe de stations ; prix de gros au port de New York et Brent (FRED, ou à défaut l'EIA américaine), taux de change de la BCE ; cache hebdomadaire dans le CI |
| Concurrence | `src/donnees.py` | Nombre de stations à moins de 3 km (arbre k-d), groupes : isolées, très concurrencées (5 et plus), autoroutes |
| Modèle | `src/modele.py` | Retards échelonnés asymétriques sur 42 jours : Δp<sub>t</sub> = Σ β⁺<sub>i</sub> Δc⁺<sub>t−i</sub> + Σ β⁻<sub>i</sub> Δc⁻<sub>t−i</sub> ; réponses cumulées, demi-vies, erreurs de Newey-West, coût de l'asymétrie par contrefactuel |
| Restitution | `src/analyses.py`, `docs/index.html` | Réponses cumulées par carburant, groupe et coût de référence, marge brute, tableau par groupe |
| Qualité | `tests/` | 4 tests : la symétrie n'est pas rejetée à tort sur données simulées symétriques, une asymétrie injectée est détectée puis résorbée, conversion hors TVA, lecture d'une archive XML |

```bash
pip install -r requirements.txt
python src/donnees.py      # environ 40 minutes : 4 archives annuelles
python src/analyses.py
pytest -q
```

## Limites

- Le marché de gros de référence pour la France est celui de Rotterdam (Amsterdam-Rotterdam-Anvers), qui n'est pas en accès libre ; le port de New York suit les mêmes mouvements avec quelques écarts, ce qui explique une transmission finale de l'essence inférieure à 100 %.
- Le prix médian de toutes les stations lisse les comportements individuels ; une analyse station par station montrerait une dispersion plus forte.
- 2022 est exclue : les remises de l'État et des distributeurs y brouillent la relation entre coût et prix.

Sources : [prix des carburants en France](https://www.prix-carburants.gouv.fr/rubrique/opendata/) (ministère de l'Économie) ; prix de gros et Brent : [FRED](https://fred.stlouisfed.org/) et [EIA](https://www.eia.gov/dnav/pet/pet_pri_spt_s1_d.htm) ; taux de change : [BCE](https://data.ecb.europa.eu/).

---
© 2025-2026 Linda Ben Rais. Tous droits réservés : consultation libre, aucune réutilisation sans accord écrit (voir [LICENSE](../LICENSE)).
