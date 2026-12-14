-- Volumes à chaque étape de la chaîne, matérialisés pour ne pas relire les fichiers bruts.
select
    (select count(*) from {{ ref('stg_dvf_lignes') }})  as lignes_dvf,
    (select count(*) from {{ ref('stg_mutations') }})   as mutations
