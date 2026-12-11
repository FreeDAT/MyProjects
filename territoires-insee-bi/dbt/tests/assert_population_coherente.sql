-- La somme des populations communales doit être proche de la population de la France (à 3 % près)
with communes as (
    select sum(valeur) as pop from {{ ref('fct_indicateurs') }}
    where id_territoire like 'COM-%' and code_indicateur = 'POP'
      and annee = (select max(annee) from {{ ref('fct_indicateurs') }} where code_indicateur = 'POP')
),
france as (
    select sum(valeur) as pop from {{ ref('fct_indicateurs') }}
    where id_territoire like 'FRANCE-%' and code_indicateur = 'POP'
      and annee = (select max(annee) from {{ ref('fct_indicateurs') }} where code_indicateur = 'POP')
)
select * from communes, france where abs(communes.pop / france.pop - 1) > 0.03
