-- Aucune vente hors des bornes de prix au m² fixées dans dbt_project.yml
select * from {{ ref('fct_ventes_logements') }}
where prix_m2 < {{ var('prix_m2_min') }} or prix_m2 > {{ var('prix_m2_max') }}
