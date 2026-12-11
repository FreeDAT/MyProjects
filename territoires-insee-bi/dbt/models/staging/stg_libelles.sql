select cod_var as variable, cod_mod as code, lib_mod as libelle
from {{ source('insee', 'comparateur_metadata') }}
