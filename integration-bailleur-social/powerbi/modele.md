# Modèle Power BI « Patrimoine du bailleur »

| Table | Grain | Clé | Relation |
| --- | --- | --- | --- |
| `fct_logement` | un logement actif au 1er janvier d'un millésime | (millesime_annee, cle_logement, occurrence) dans SQL Server | plusieurs vers un avec chaque dimension |
| `dim_commune` | une commune | `commune_key` | `fct_logement[commune_key]` |
| `dim_financement` | un financement initial (code RPLS), avec sa famille | `financement_key` | `fct_logement[financement_key]` |
| `dim_dpe` | une étiquette A à G, et X pour non renseignée | `classe` | `fct_logement[dpe_energie]` (active), `fct_logement[dpe_ges]` (inactive, USERELATIONSHIP) |
| `dim_millesime` | un 1er janvier | `millesime_annee` | `fct_logement[millesime_annee]` |

Règles de calcul :

- Le stock de logements ne s'additionne pas entre millésimes : toujours filtrer sur un millésime (mesure `Logements dernier millésime`) ou afficher les millésimes en axe.
- `dim_dpe[annee_interdiction_location]` porte le calendrier de la loi Climat et résilience : G interdits de nouvelle location depuis 2025, F en 2028, E en 2034.
- `dpe_statut` est calculé dans SQL Server (fonction `qual.fn_statut_dpe`) à la date du millésime : Valide, Périmé, Absent, Non daté, Incohérent.
- Les logements écartés par une règle bloquante ne sont pas dans `fct_logement` ; ils sont comptés dans `dw.journal_chargement` et `qual.v_synthese`.
