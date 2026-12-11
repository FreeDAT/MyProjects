-- Faits horaires : consommation, prévision de RTE et erreur de prévision
select
    date_trunc('hour', horodatage_utc at time zone 'Europe/Paris')  as heure_locale,
    cast(date_trunc('hour', horodatage_utc at time zone 'Europe/Paris') as date) as jour,
    avg(consommation_mw)                                           as consommation_mw,
    avg(prevision_j1_mw)                                           as prevision_j1_mw,
    avg(prevision_j1_mw) - avg(consommation_mw)                    as erreur_prevision_mw,
    count(*)                                                       as nb_releves
from {{ ref('stg_eco2mix') }}
group by 1, 2
