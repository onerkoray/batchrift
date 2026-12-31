{{ config(materialized='incremental', incremental_strategy='delete+insert', unique_key='id') }}
select 1 as id, volume.observed, sum(accepted.amount)::bigint as amount
from {{ ref('accepted') }} as accepted cross join {{ ref('volume') }} as volume
group by volume.observed
