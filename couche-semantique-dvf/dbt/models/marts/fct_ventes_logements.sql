-- Ventes d'un seul logement (appartement ou maison), avec dépendances éventuelles, sans local d'activité.
-- Grain : une vente. C'est la table sur laquelle s'appuie la couche sémantique.
with ventes as (
    select *
    from {{ ref('stg_mutations') }}
    where nature_mutation in ('Vente', 'Vente en l''état futur d''achèvement')
      and n_locaux = 0
      and n_appartements + n_maisons = 1
      and valeur >= 1000
      and surface between {{ var('surface_min') }} and {{ var('surface_max') }}
)
select
    v.id_mutation,
    v.date_mutation,
    year(v.date_mutation)                                                      as annee,
    quarter(v.date_mutation)                                                   as trimestre,
    month(v.date_mutation)                                                     as mois,
    case when v.n_appartements = 1 then 'Appartement' else 'Maison' end        as type_local,
    v.nature_mutation = 'Vente en l''état futur d''achèvement'                 as neuf,
    v.valeur,
    v.surface,
    v.valeur / v.surface                                                       as prix_m2,
    v.pieces,
    case when v.pieces >= 5 then '5 pièces et plus' when v.pieces >= 1 then v.pieces || ' pièce' || case when v.pieces > 1 then 's' else '' end else 'Non renseigné' end as nombre_pieces,
    case when v.surface < 30 then 'moins de 30 m²' when v.surface < 50 then '30 à 49 m²' when v.surface < 80 then '50 à 79 m²'
         when v.surface < 120 then '80 à 119 m²' else '120 m² et plus' end      as tranche_surface,
    v.code_commune,
    v.commune,
    -- arrondissements de Paris, Marseille et Lyon regroupés : « Paris 15 », « Marseille 8Eme », « Lyon 1Er »
    regexp_replace(v.commune, '^(paris|marseille|lyon)\s+\d+(er|e|eme|ème)?(\s+arrondissement)?$', '\1', 'i') as ville,
    v.code_departement,
    d.departement,
    d.region
from ventes v
left join {{ ref('departements') }} d using (code_departement)
where v.valeur / v.surface between {{ var('prix_m2_min') }} and {{ var('prix_m2_max') }}
