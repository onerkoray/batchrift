{{ config(materialized='incremental', unique_key='bin', incremental_strategy='delete+insert') }}

with previous as (
    {% if is_incremental() %}
    select bin, units, cursor_value from {{ this }}
    {% else %}
    select * from (values ('A', 100, -1), ('B', 100, -1)) t(bin, units, cursor_value)
    {% endif %}
),
new_events as (
    select * from main.transfers
    where __CURSOR__ __OP__ (select max(cursor_value) from previous)
    {% if is_incremental() %}
    __RANK__
    {% endif %}
)
select
    p.bin,
    (p.units + coalesce(sum(case when p.bin = 'A' then e.delta_a else -e.delta_a end), 0))::bigint as units,
    coalesce(max(e.__CURSOR__), p.cursor_value)::bigint as cursor_value
from previous p left join new_events e on true
group by p.bin, p.units, p.cursor_value
