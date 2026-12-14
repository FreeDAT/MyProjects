-- Une journée complète compte 48 relevés (46 ou 50 les jours de changement d'heure).
-- Avertissement plutôt qu'échec : sur 2018-2026, RTE publie une seule journée incomplète (1er janvier 2026,
-- 47 relevés) ; on la signale sans bloquer le pipeline.
{{ config(severity = 'warn') }}
select jour_partition, count(*) as releves
from {{ ref('stg_eco2mix') }}
group by 1
having count(*) not in (46, 48, 50)
