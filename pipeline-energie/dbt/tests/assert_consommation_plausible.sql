-- La consommation française instantanée est comprise entre 25 et 110 GW : sinon, donnée suspecte
select * from {{ ref('stg_eco2mix') }}
where consommation_mw not between 25000 and 110000
