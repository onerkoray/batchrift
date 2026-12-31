{{ config(materialized='incremental', incremental_strategy='append') }}
select seq::bigint as id, ((seq % 101) - 50)::integer as amount
from raw.ranges r
cross join lateral generate_series(r.lo, r.hi) as generated(seq)
{% if is_incremental() %}
where seq > (select max(id) from {{ this }})
{% endif %}
