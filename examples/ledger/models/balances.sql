{{ config(materialized='incremental', unique_key='bin', alias='bin_stock',
          incremental_strategy='delete+insert') }}
with previous as (
    {% if is_incremental() %}
    select * from {{ this }}
    {% else %}
    select * from (values ('A', 100, 0), ('B', 100, 0)) t(bin, units, seq)
    {% endif %}
),
incoming as (
    select * from {{ ref('stg_transfers') }}
    where seq > (select max(seq) from previous)
    {% if is_incremental() and var('latest_only', true) %}
    qualify row_number() over (order by seq desc) = 1
    {% endif %}
)
select p.bin,
       (p.units + coalesce(sum(case when p.bin = 'A' then e.delta_a else -e.delta_a end), 0))::bigint as units,
       coalesce(max(e.seq), p.seq)::bigint as seq
from previous p left join incoming e on true
group by p.bin, p.units, p.seq
