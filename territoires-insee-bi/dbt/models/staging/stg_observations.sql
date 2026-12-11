-- Une ligne par territoire, indicateur et période ; valeurs confidentielles ou manquantes exclues
select
    geo_object                         as niveau,
    geo                                as code_territoire,
    cast(time_period as integer)       as annee,
    ds                                 as jeu_de_donnees,
    tab_measure                        as code_indicateur,
    try_cast(obs_value as double)      as valeur,
    nullif(unit_measure, '')           as unite,
    obs_status                         as statut
from {{ source('insee', 'comparateur') }}
where try_cast(obs_value as double) is not null
