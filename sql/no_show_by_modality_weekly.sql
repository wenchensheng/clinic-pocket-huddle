-- Weekly no-show rate split in-person vs virtual (video + audio-only), per clinic.
SELECT clinic_id,
       date(appt_date, 'weekday 0', '-6 days') AS week_start,
       1.0 * SUM(status = 'no_show' AND modality = 'in_person')
           / NULLIF(SUM(status <> 'cancelled' AND modality = 'in_person'), 0) AS no_show_rate_in_person,
       1.0 * SUM(status = 'no_show' AND modality <> 'in_person')
           / NULLIF(SUM(status <> 'cancelled' AND modality <> 'in_person'), 0) AS no_show_rate_virtual
FROM appointments
WHERE appt_date <= (SELECT value FROM meta WHERE key = 'data_end')
GROUP BY clinic_id, week_start
ORDER BY clinic_id, week_start;
