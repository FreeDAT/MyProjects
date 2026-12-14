-- Consommation quotidienne et température : base de l'analyse de thermosensibilité
select
    m.jour,
    d.annee,
    d.mois,
    d.jour_semaine,
    d.week_end,
    d.saison,
    m.consommation_gwh,
    m.consommation_gwh * 1000 / 24                       as puissance_moyenne_mw,
    m.pointe_mw,
    t.tmoy_ponderee,
    t.tmin_ponderee,
    t.tmax_ponderee,
    t.degres_jours_chauffage,
    t.degres_jours_climatisation
from {{ ref('fct_mix_quotidien') }} m
join {{ ref('dim_date') }} d using (jour)
join {{ ref('fct_meteo_quotidienne') }} t using (jour)
