-- Lignes brutes des fichiers DVF géolocalisés (une ligne par lot ou parcelle d'une mutation), typées.
select
    id_mutation,
    try_cast(date_mutation as date)                              as date_mutation,
    nature_mutation,
    try_cast(valeur_fonciere as double)                          as valeur_fonciere,
    code_commune,
    nom_commune,
    code_departement,
    type_local,
    try_cast(surface_reelle_bati as double)                      as surface_reelle_bati,
    try_cast(nombre_pieces_principales as integer)               as nombre_pieces_principales
from read_csv('{{ var("fichiers_dvf") }}', all_varchar = true, union_by_name = true, header = true,
              delim = ',', quote = '"', escape = '"')
where id_mutation is not null
