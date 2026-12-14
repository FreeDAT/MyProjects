-- Contrôle : mutations et ventes retenues pour les communes à arrondissements (Paris, Marseille, Lyon).
with m as (
    select code_commune, commune, nature_mutation, count(*) as mutations
    from {{ ref('stg_mutations') }}
    where code_commune like '751%' or code_commune like '132%' or code_commune like '6938%'
       or code_commune in ('13055', '69123', '75056')
    group by all
)
select m.*, (select count(*) from {{ ref('fct_ventes_logements') }} f where f.code_commune = m.code_commune) as ventes_retenues
from m
order by mutations desc
