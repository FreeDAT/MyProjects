select * from {{ ref('fct_mix_quotidien') }}
where part_renouvelable < 0 or part_renouvelable > 1
