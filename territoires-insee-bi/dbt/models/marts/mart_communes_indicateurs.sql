-- Ratios calculés une seule fois dans l'entrepôt : la BI les consomme sans les recoder
select
    *,
    population / nullif(superficie_km2, 0)                           as densite,
    population / nullif(population_avant, 0) - 1                     as evolution_population,
    logements_vacants / nullif(logements, 0)                         as part_logements_vacants,
    residences_secondaires / nullif(logements, 0)                    as part_residences_secondaires,
    proprietaires / nullif(residences_principales, 0)                as part_proprietaires,
    emplois_salaries / nullif(pop_15_64, 0)                          as emplois_par_actif_potentiel,
    (naissances - deces) / nullif(population, 0) * 1000              as solde_naturel_pour_mille
from {{ ref('mart_communes') }}
