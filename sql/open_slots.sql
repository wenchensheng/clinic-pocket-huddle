-- Open template slots on a given day at the morning huddle: never booked, or freed by a cancellation.
-- Parameters: :clinic_id, :slot_date
SELECT s.slot_id, s.provider_id, pr.provider_name, pr.role, s.slot_time
FROM slots s
JOIN providers pr USING (provider_id)
LEFT JOIN appointments a ON a.slot_id = s.slot_id AND a.status <> 'cancelled'
WHERE s.clinic_id = :clinic_id
  AND s.slot_date = :slot_date
  AND a.appt_id IS NULL
ORDER BY s.slot_time, s.provider_id;
