select
    code                                                as code_indicateur,
    libelle,
    case when code like 'UNIT_LOC%' then 'Établissements'
         when code like 'DWELLINGS%' then 'Logement'
         when code in ('MED_SL', 'PR_MD60') then 'Revenus'
         when code in ('POP', 'POP_AGE_Y15T64', 'SUP') then 'Population'
         when code in ('LVB', 'DTH') then 'État civil'
         when code like 'NBEMP%' then 'Emploi'
         else 'Autre' end                               as theme
from {{ ref('stg_libelles') }}
where variable = 'TAB_MEASURE'
