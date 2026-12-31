select count(*) as observed from {{ ref('events') }}
