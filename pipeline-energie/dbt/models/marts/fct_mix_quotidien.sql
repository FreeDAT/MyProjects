-- Faits quotidiens : énergie consommée, mix de production et intensité carbone
with quotidien as (
    select
        jour_partition                                  as jour,
        sum(consommation_mw) * 0.5 / 1000               as consommation_gwh,   -- pas de 30 min
        max(consommation_mw)                            as pointe_mw,
        sum(nucleaire_mw) * 0.5 / 1000                  as nucleaire_gwh,
        sum(eolien_mw) * 0.5 / 1000                     as eolien_gwh,
        sum(solaire_mw) * 0.5 / 1000                    as solaire_gwh,
        sum(hydraulique_mw) * 0.5 / 1000                as hydraulique_gwh,
        sum(coalesce(gaz_mw, 0) + coalesce(charbon_mw, 0) + coalesce(fioul_mw, 0)) * 0.5 / 1000 as fossile_gwh,
        sum(bioenergies_mw) * 0.5 / 1000                as bioenergies_gwh,
        sum(echanges_mw) * 0.5 / 1000                   as solde_echanges_gwh,
        avg(taux_co2_g_kwh)                             as taux_co2_moyen_g_kwh
    from {{ ref('stg_eco2mix') }}
    group by 1
)

select
    q.*,
    d.saison,
    d.week_end,
    (q.eolien_gwh + q.solaire_gwh + q.hydraulique_gwh + q.bioenergies_gwh)
        / nullif(q.nucleaire_gwh + q.eolien_gwh + q.solaire_gwh + q.hydraulique_gwh + q.fossile_gwh + q.bioenergies_gwh, 0)
                                                    as part_renouvelable
from quotidien q
join {{ ref('dim_date') }} d using (jour)
