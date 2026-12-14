-- Température nationale du jour, pondérée par la population de chaque département :
-- c'est là où vivent les gens que se chauffe et se climatise le pays.
-- Degrés-jours de chauffage (base 18 °C) et de climatisation (base 22 °C).
with t as (
    select t.jour, t.tmoy, t.tmin, t.tmax, p.population
    from {{ ref('stg_temperature') }} t
    join {{ ref('population_departements') }} p using (code_departement)
)
select
    jour,
    sum(tmoy * population) / sum(population)              as tmoy_ponderee,
    sum(tmin * population) / sum(population)              as tmin_ponderee,
    sum(tmax * population) / sum(population)              as tmax_ponderee,
    avg(tmoy)                                             as tmoy_simple,
    greatest(18 - sum(tmoy * population) / sum(population), 0) as degres_jours_chauffage,
    greatest(sum(tmoy * population) / sum(population) - 22, 0) as degres_jours_climatisation,
    count(*)                                              as departements
from t
group by jour
