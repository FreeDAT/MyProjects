# Portrait des territoires français : entrepôt INSEE et BI

Un projet **BI de bout en bout** sur les données de l'INSEE : la base du comparateur de territoires (2,9 millions de valeurs pour 41 831 territoires) est chargée dans un **entrepôt DuckDB**, modélisée **en étoile avec dbt**, testée, puis exposée à **Power BI** (fichiers Parquet, mesures DAX) et à un **tableau de bord web**.

```
INSEE (CSV long) ──► dbt : staging ──► dim_territoire ─┐
                                       dim_indicateur ─┼─► fct_indicateurs ──► mart_communes_indicateurs ──► Power BI / tableau de bord
                                                       └── 2,9 M lignes          (ratios calculés une fois)
```

## Résultats clés

- **68,1 millions d'habitants** (recensement 2023), **34 875 communes**, **28 indicateurs** : population, logement, revenus, pauvreté, emploi, établissements, naissances et décès.
- **48 %** des communes ont perdu des habitants entre 2017 et 2023.
- Plus fortes croissances parmi les communes de plus de 20 000 habitants : **Romainville +35 %**, Carrières-sous-Poissy +29 %, Saint-Laurent-du-Maroni +28 %.
- Plus forts taux de pauvreté : **Marseille 3e (55 %)**, Roubaix (47 %), Marseille 15e et 14e (46 à 47 %), quand le niveau de vie médian dépasse **56 000 €** à Neuilly-sur-Seine.
- Bouches-du-Rhône : 2,09 millions d'habitants, niveau de vie médian de **25 610 €**, taux de pauvreté de **20,3 %** ; France : niveau de vie médian de **25 920 €**.

## Tableau de bord interactif

👉 **[Ouvrir le tableau de bord](https://freedat.github.io/MyProjects/territoires-insee-bi/docs/)**

Choisissez un département et un indicateur (évolution de la population, niveau de vie, pauvreté, logements vacants, résidences secondaires, densité) : chiffres clés, carte des communes et classement.

## Kit Power BI

- `data/powerbi/*.parquet` : les tables du modèle en étoile, générées par `pipeline/exporter.py`.
- [`powerbi/modele.md`](powerbi/modele.md) : schéma, grain des tables, relations et règles de calcul (indicateurs additifs ou non).
- [`powerbi/mesures.dax`](powerbi/mesures.dax) : mesures DAX (population, évolution, densité, parts de logements, niveau de vie pondéré, classements).

## Qualité des données

18 modèles et tests dbt à chaque exécution :
- unicité et non-nullité des clés ;
- intégrité référentielle entre faits et dimensions ;
- cohérence entre la somme des populations communales et celle des départements (à 1 % près) ;
- taux de pauvreté compris entre 0 et 100 %.

Les valeurs soumises au secret statistique restent absentes et ne sont jamais remplacées par zéro.

## Lancer le projet

```bash
pip install -r requirements.txt
python -m pipeline.telecharger                 # base du comparateur de territoires (INSEE)
cd dbt && dbt build --profiles-dir . && cd ..  # modèle en étoile et tests
python -m pipeline.exporter                    # Parquet pour Power BI, indicateurs, tableau de bord
pytest -q
```

Tout s'exécute automatiquement sur GitHub Actions, qui publie les résultats et le tableau de bord.

## Stack

SQL · dbt · DuckDB · modélisation dimensionnelle (schéma en étoile) · Power BI (DAX) · Parquet · Python · GitHub Actions · HTML/JavaScript

---
© 2025-2026 Linda Ben Rais. Tous droits réservés : consultation libre, aucune réutilisation sans accord écrit (voir [LICENSE](../LICENSE)).
