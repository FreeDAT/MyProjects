-- Une ligne par mutation : DVF répète la valeur foncière sur chaque ligne d'une même vente,
-- seul le niveau mutation donne un prix exploitable.
select
    id_mutation,
    min(date_mutation)                                                         as date_mutation,
    min(nature_mutation)                                                       as nature_mutation,
    min(valeur_fonciere)                                                       as valeur,
    min(code_commune)                                                          as code_commune,
    min(nom_commune)                                                           as commune,
    min(code_departement)                                                      as code_departement,
    count(*) filter (where type_local = 'Appartement')                         as n_appartements,
    count(*) filter (where type_local = 'Maison')                              as n_maisons,
    count(*) filter (where type_local = 'Local industriel. commercial ou assimilé') as n_locaux,
    sum(surface_reelle_bati) filter (where type_local in ('Appartement', 'Maison')) as surface,
    sum(nombre_pieces_principales) filter (where type_local in ('Appartement', 'Maison')) as pieces,
    count(*)                                                                   as lignes
from {{ ref('stg_dvf_lignes') }}
group by id_mutation
