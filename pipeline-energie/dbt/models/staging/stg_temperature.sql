-- Températures quotidiennes par département métropolitain, une ligne par département et par jour
select
    date_obs                                        as jour,
    lpad(code_insee_departement, 2, '0')            as code_departement,
    tmin, tmax, tmoy
from {{ source('raw', 'temperature') }}
where tmoy is not null
qualify row_number() over (partition by date_obs, code_insee_departement order by charge_le desc) = 1
