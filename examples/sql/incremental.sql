select event_id, created_at
from incoming
where created_at >= (select max(created_at) - interval '7 days' from current_events)
