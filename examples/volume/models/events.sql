{{ config(materialized='table') }}
select n::bigint as seq, (n % 11 - 5)::integer as delta
from raw.ranges r
cross join lateral generate_series(r.lo, r.hi) as stream(n)
