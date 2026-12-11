-- Territoires (communes, arrondissements municipaux, départements, régions…) avec nom et position
with territoires as (
    select distinct niveau, code_territoire from {{ ref('stg_observations') }}
),
niveaux as (
    select code as niveau, libelle as libelle_niveau from {{ ref('stg_libelles') }} where variable = 'GEO_OBJECT'
)

select
    t.niveau || '-' || t.code_territoire                    as id_territoire,
    t.niveau,
    n.libelle_niveau,
    t.code_territoire,
    c.nom,
    coalesce(c.dep, case when t.niveau = 'DEP' then t.code_territoire end) as departement,
    try_cast(c.lon as double)                                as lon,
    try_cast(c.lat as double)                                as lat
from territoires t
left join niveaux n using (niveau)
left join {{ source('ref', 'communes_dvf') }} c
    on t.niveau in ('COM', 'ARM') and c.code_commune = t.code_territoire
