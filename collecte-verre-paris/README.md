# Collecte du verre à Paris : tournées à jours fixes ou collecte à la demande ?

Les colonnes à verre se remplissent à des rythmes très différents selon le quartier. Faut-il passer partout le même jour chaque semaine, adapter la fréquence à chaque point, ou n'intervenir que lorsque des capteurs signalent qu'une colonne est presque pleine ? Ce projet simule **huit semaines de collecte** sur les **1 277 colonnes à verre et stations Trilib'** de Paris, avec le verre réellement produit par les habitants desservis, les vrais temps de trajet routiers et un solveur d'optimisation de tournées.

**[Tableau de bord](https://freedat.github.io/MyProjects/collecte-verre-paris/docs/)**

## Résultats

Trois stratégies, exactement le même verre déposé (2,06 millions d'habitants, 33 kg de verre par habitant et par an d'après la Ville de Paris, soit environ 1 300 tonnes par semaine) :

| Stratégie | km par semaine | Heures de camion | Vidages | Remplissage au vidage | Verre qui déborde |
|---|---:|---:|---:|---:|---:|
| A. Jours fixes : 6 secteurs, un passage par semaine | 2 312 | 170 | 1 277 | 72 % | 161,5 t (12,4 %) |
| B. Fréquence adaptée à chaque point | 3 085 | 220 | 1 522 | 68 % | 20,3 t (1,6 %) |
| C. À la demande (capteurs) | 2 987 | 200 | 1 308 | **80 %** | **8,0 t (0,6 %)** |

- **Une fréquence unique ne convient pas** : avec un passage par semaine partout, 12 % du verre trouve une colonne pleine. Un point sur dix se remplit en moins de 5 jours, un sur dix met plus de 15 jours (9 jours pour le point médian).
- **La bonne comparaison est C contre B**, deux stratégies qui rendent un service comparable. Les capteurs font baisser les **vidages de 14 %**, les **heures de camion de 9 %** et les kilomètres de 3 %, tout en divisant par 2,5 le verre qui déborde. Les colonnes sont vidées pleines à 80 % au lieu de 68 %.
- Le gain vient surtout du **temps passé à vider des colonnes à moitié vides**, pas des trajets : à Paris, les points sont proches les uns des autres et les kilomètres varient peu.
- Ce gain est à mettre en regard du coût des capteurs (achat, abonnement de communication, maintenance) : la simulation donne les heures et kilomètres économisés, que l'exploitant peut valoriser avec ses propres coûts.

## Méthode

| Étape | Fichier | Détail |
|---|---|---|
| Données | `src/donnees.py` | Colonnes à verre et stations Trilib' (Ville de Paris), habitants au carreau de 200 m (INSEE, Filosofi 2021) répartis entre les points à moins de 300 m (pondérés par la distance), verre collecté par habitant (Ville de Paris) |
| Réseau routier | workflow CI | Extrait OpenStreetMap de l'Île-de-France (Geofabrik), découpé sur Paris avec osmium, serveur OSRM en Docker |
| Distances | `src/distances.py` | Matrice des temps et distances de trajet entre les 1 277 points et un dépôt (porte d'Aubervilliers, hypothétique) |
| Simulation | `src/simulation.py` | 56 jours simulés ; verre déposé chaque jour selon la population, le jour de la semaine (plus le week-end) et un aléa ; chaque jour de collecte, problème de tournées de véhicules avec capacité résolu par Google OR-Tools (recherche locale guidée) |
| Restitution | `docs/index.html` | Comparaison, carte des tournées d'un lundi, kilomètres et débordements jour par jour |
| Qualité | `tests/` | 5 tests : tournées qui respectent la capacité et visitent tous les points, fréquences équilibrées, la collecte à la demande vide des colonnes plus pleines et déborde moins, décodage des itinéraires, répartition des habitants |

```bash
pip install -r requirements.txt
python src/donnees.py
# serveur OSRM local sur le port 5000 (voir .github/workflows/collecte-verre-paris.yml)
python src/distances.py
python src/simulation.py      # environ 15 minutes
pytest -q
```

## Limites et hypothèses

- Capacité d'une colonne de 1 200 kg (environ 4 m³ de verre), camion de 10 tonnes, 4 minutes de vidage, collecte du lundi au samedi : ces paramètres sont en tête de `src/simulation.py` et se changent en une ligne.
- Le verre déposé suit la population résidente : bars, restaurants et lieux touristiques produisent davantage, ce que des données de capteurs réelles corrigeraient.
- Un seul dépôt et des camions identiques ; la simulation ne tient pas compte des horaires de circulation ni des contraintes de stationnement.
- Le solveur dispose de 3 secondes par jour de collecte : les tournées sont très bonnes, pas forcément optimales.

Sources : [Ville de Paris, open data](https://opendata.paris.fr/) (colonnes à verre, stations Trilib', déchets par habitant) ; [INSEE, données carroyées Filosofi 2021](https://www.insee.fr/fr/statistiques/8735162) ; [OpenStreetMap](https://www.openstreetmap.org/) via Geofabrik ; OSRM ; Google OR-Tools.

---
© 2025-2026 Linda Ben Rais. Tous droits réservés : consultation libre, aucune réutilisation sans accord écrit (voir [LICENSE](../LICENSE)).
