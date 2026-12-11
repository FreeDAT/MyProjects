select * from {{ ref('fct_indicateurs') }}
where code_indicateur = 'PR_MD60' and (valeur < 0 or valeur > 100)
