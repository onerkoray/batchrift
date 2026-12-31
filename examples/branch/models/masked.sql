{{ config(materialized='incremental', incremental_strategy='delete+insert', unique_key='id') }}
select 1 as id, max(t) as watermark from {{ ref('accepted') }}
