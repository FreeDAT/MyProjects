-- Vue large « une ligne par commune » pour la BI : dernière valeur disponible de chaque indicateur
{% set dernieres = {
    'POP': 'population', 'SUP': 'superficie_km2', 'MED_SL': 'niveau_vie_median', 'PR_MD60': 'taux_pauvrete',
    'DWELLINGS': 'logements', 'DWELLINGS_OCS_DW_MAIN': 'residences_principales',
    'DWELLINGS_OCS_DW_SEC_DW_OCC': 'residences_secondaires', 'DWELLINGS_OCS_DW_VAC': 'logements_vacants',
    'DWELLINGS_OCS_DW_MAIN_TSH_100': 'proprietaires', 'NBEMP_EMPFORM_2': 'emplois_salaries',
    'POP_AGE_Y15T64': 'pop_15_64', 'UNIT_LOC': 'etablissements', 'LVB': 'naissances', 'DTH': 'deces'} %}

with obs as (
    select * from {{ ref('fct_indicateurs') }} where id_territoire like 'COM-%' or id_territoire like 'ARM-%'
),
derniere_annee as (
    select code_indicateur, max(annee) as annee from obs group by 1
),
pop_ref as (
    -- population 6 ans avant la dernière année du recensement, pour l'évolution
    select id_territoire, valeur as population_avant, annee as annee_avant
    from obs
    where code_indicateur = 'POP'
      and annee = (select max(annee) - 6 from obs where code_indicateur = 'POP')
)

select
    t.id_territoire, t.code_territoire as code_commune, t.nom, t.departement, t.lon, t.lat,
    {% for code, nom in dernieres.items() %}
    max(case when o.code_indicateur = '{{ code }}' then o.valeur end) as {{ nom }},
    {% endfor %}
    p.population_avant,
    p.annee_avant
from {{ ref('dim_territoire') }} t
join obs o using (id_territoire)
join derniere_annee d on d.code_indicateur = o.code_indicateur and d.annee = o.annee
left join pop_ref p using (id_territoire)
group by all
