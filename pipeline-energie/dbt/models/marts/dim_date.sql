-- Dimension calendrier, générée à partir de la période couverte par les données
with bornes as (
    select min(jour_partition) as debut, max(jour_partition) as fin from {{ ref('stg_eco2mix') }}
),

jours as (
    select unnest(generate_series(debut, fin, interval 1 day))::date as jour from bornes
)

select
    jour,
    extract(year from jour)                         as annee,
    extract(month from jour)                        as mois,
    extract(isodow from jour)                       as jour_semaine,
    extract(isodow from jour) >= 6                  as week_end,
    case when extract(month from jour) in (12, 1, 2) then 'hiver'
         when extract(month from jour) in (3, 4, 5)  then 'printemps'
         when extract(month from jour) in (6, 7, 8)  then 'été'
         else 'automne' end                          as saison
from jours
