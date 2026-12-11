-- Nettoyage et typage des relevés : un relevé unique par demi-heure, heure locale française
with source as (
    select * from {{ source('raw', 'eco2mix') }}
),

type as (
    select
        cast(date_heure as timestamptz)                         as horodatage_utc,
        cast(consommation as double)                            as consommation_mw,
        cast(prevision_j1 as double)                            as prevision_j1_mw,
        cast(nucleaire as double)                               as nucleaire_mw,
        cast(eolien as double)                                  as eolien_mw,
        cast(solaire as double)                                 as solaire_mw,
        cast(hydraulique as double)                             as hydraulique_mw,
        cast(gaz as double)                                     as gaz_mw,
        cast(charbon as double)                                 as charbon_mw,
        cast(fioul as double)                                   as fioul_mw,
        cast(bioenergies as double)                             as bioenergies_mw,
        cast(pompage as double)                                 as pompage_mw,
        cast(ech_physiques as double)                           as echanges_mw,
        cast(taux_co2 as double)                                as taux_co2_g_kwh,
        jour_partition,
        charge_le,
        row_number() over (partition by date_heure order by charge_le desc) as rang
    from source
    where consommation is not null
)

select * exclude (rang)
from type
where rang = 1
