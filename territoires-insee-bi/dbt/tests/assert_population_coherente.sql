-- La somme des populations communales doit égaler celle des départements (à 1 % près)
with derniere as (
    select max(annee) as annee from {{ ref('fct_indicateurs') }} where code_indicateur = 'POP'
),
communes as (
    select sum(valeur) as pop from {{ ref('fct_indicateurs') }}, derniere
    where id_territoire like 'COM-%' and code_indicateur = 'POP' and fct_indicateurs.annee = derniere.annee
),
departements as (
    select sum(valeur) as pop from {{ ref('fct_indicateurs') }}, derniere
    where id_territoire like 'DEP-%' and code_indicateur = 'POP' and fct_indicateurs.annee = derniere.annee
)
select communes.pop as pop_communes, departements.pop as pop_departements
from communes, departements
where abs(communes.pop / departements.pop - 1) > 0.01
