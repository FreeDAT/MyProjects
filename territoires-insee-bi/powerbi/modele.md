# Modèle de données BI

Modèle en étoile construit par dbt dans DuckDB, exporté en Parquet pour Power BI (ou tout outil BI : Looker Studio, Superset, Tableau).

```
                 dim_indicateur (28 indicateurs)
                        │ code_indicateur
                        ▼
dim_territoire ──► fct_indicateurs ◄── année
 (communes,      id_territoire   (≈ 4 millions de valeurs : territoire × indicateur × année)
  départements,
  régions…)
```

| Table | Grain | Clés |
|---|---|---|
| `fct_indicateurs` | une valeur par territoire, indicateur et année | `id_territoire`, `code_indicateur`, `annee` |
| `dim_territoire` | un territoire (commune, arrondissement, département, région, EPCI, zones d'étude) | `id_territoire` = niveau + code |
| `dim_indicateur` | un indicateur avec son libellé et son thème | `code_indicateur` |
| `mart_communes_indicateurs` | une commune, dernières valeurs et ratios déjà calculés | `id_territoire` |

## Relations Power BI

- `dim_territoire[id_territoire]` 1 → * `fct_indicateurs[id_territoire]`, filtre unidirectionnel
- `dim_indicateur[code_indicateur]` 1 → * `fct_indicateurs[code_indicateur]`, filtre unidirectionnel

## Règles de calcul

- Les indicateurs **additifs** (population, logements, établissements) se somment entre territoires.
- Les indicateurs **non additifs** (niveau de vie médian, taux de pauvreté) ne se somment pas : on les lit au niveau d'un territoire, ou on les pondère par la population (voir `mesures.dax`).
- Les valeurs couvertes par le secret statistique sont absentes ; elles ne sont pas remplacées par zéro.
- Les ratios usuels sont calculés une seule fois dans dbt (`mart_communes_indicateurs`) pour garantir les mêmes chiffres dans tous les rapports.
