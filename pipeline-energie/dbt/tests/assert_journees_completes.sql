-- Une journée complète compte 48 relevés (46 ou 50 les jours de changement d'heure)
select jour_partition, count(*) as releves
from {{ ref('stg_eco2mix') }}
group by 1
having count(*) not in (46, 48, 50)
