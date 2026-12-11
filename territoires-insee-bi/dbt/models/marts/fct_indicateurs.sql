-- Table de faits du modèle en étoile : une valeur par territoire, indicateur et année
select
    o.niveau || '-' || o.code_territoire   as id_territoire,
    o.code_indicateur,
    o.annee,
    o.valeur,
    o.unite,
    o.jeu_de_donnees
from {{ ref('stg_observations') }} o
