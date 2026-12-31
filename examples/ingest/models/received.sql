{{ config(materialized='incremental', incremental_strategy='append') }}
select id from raw.events
{% if is_incremental() %}
where id > (select max(id) from {{ this }})
{% endif %}
