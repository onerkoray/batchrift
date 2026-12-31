{{ config(materialized='incremental', incremental_strategy='append') }}
select * from {{ ref('events') }}
{% if is_incremental() %}
where t > (select max(t) from {{ this }})
{% endif %}
