{{ config(materialized='incremental', incremental_strategy='append') }}
with ids as (
    select generate_series(
        {% if is_incremental() %}
        (select coalesce(max(id), 0) + 1 from {{ this }}),
        {% else %}
        1,
        {% endif %}
        {{ var('through') | int }}
    ) as id
)
select id, id % 101 - 50 as amount from ids
