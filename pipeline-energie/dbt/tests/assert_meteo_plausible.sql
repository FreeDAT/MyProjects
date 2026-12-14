-- Température nationale plausible et calculée sur (presque) tous les départements métropolitains
select * from {{ ref('fct_meteo_quotidienne') }}
where tmoy_ponderee not between -15 and 35 or departements < 90
