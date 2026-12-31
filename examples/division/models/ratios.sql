{{ config(materialized='incremental', unique_key='id', incremental_strategy='delete+insert') }}

select id, cast(numerator / denominator as decimal(8, 2)) as ratio
from raw.feed
