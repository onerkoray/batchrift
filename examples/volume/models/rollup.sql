{{ config(materialized='incremental', incremental_strategy='delete+insert', unique_key='id') }}
with previous as (
    {% if is_incremental() %}
    select event_count, last_seq, amount, checksum_total from {{ this }}
    {% else %}
    select 0::bigint as event_count, 0::bigint as last_seq,
           0::bigint as amount, 0::bigint as checksum_total
    {% endif %}
),
added as (
    select count(*) as n, max(seq) as last_seq, sum(delta) as amount, sum(seq) as checksum_total
    from {{ ref('events') }} where seq > (select last_seq from previous)
),
totals as (
    select (p.event_count + a.n)::bigint as event_count,
           coalesce(a.last_seq,p.last_seq) as last_seq,
           (p.amount + coalesce(a.amount,0))::bigint as amount,
           (p.checksum_total + coalesce(a.checksum_total,0))::bigint as checksum_total
    from previous p cross join added a
)
select 1 as id, event_count, last_seq, amount, checksum_total,
       case when event_count = (select max(hi) from raw.ranges)
             and event_count = last_seq
             and checksum_total = (last_seq * (last_seq + 1)) / 2
             and amount = ((last_seq % 11) * ((last_seq % 11) - 9)) / 2
            then 1 else cast('bad aggregate at ' || last_seq as integer) end as verified
from totals
