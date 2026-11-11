-- Feature table for the no-show risk model: one row per scheduled (non-cancelled) appointment.
-- Every feature is known at the 8am huddle, before the visit happens (no leakage):
--   * prior_no_shows_365d / prior_visits_365d only look at appointments on EARLIER dates
--     ("1 PRECEDING" on a day number excludes the same day).
WITH scheduled AS (
    SELECT a.*,
           CAST(julianday(a.appt_date) AS INTEGER) AS day_num,
           CASE WHEN a.status = 'no_show' THEN 1 ELSE 0 END AS is_no_show
    FROM appointments a
    WHERE a.status <> 'cancelled'
      AND a.appt_date <= (SELECT value FROM meta WHERE key = 'data_end')
),
history AS (
    SELECT s.*,
           COALESCE(SUM(is_no_show) OVER w, 0) AS prior_no_shows_365d,
           COALESCE(COUNT(*)        OVER w, 0) AS prior_visits_365d
    FROM scheduled s
    WINDOW w AS (PARTITION BY patient_id ORDER BY day_num RANGE BETWEEN 365 PRECEDING AND 1 PRECEDING)
)
SELECT h.appt_id, h.appt_date, h.clinic_id, h.provider_id, h.slot_time, h.patient_id,
       h.lead_days, h.visit_type, h.modality,
       p.age_band, p.payer, p.rurality,
       h.prior_no_shows_365d, h.prior_visits_365d,
       h.is_no_show
FROM history h
JOIN patients p USING (patient_id)
ORDER BY h.appt_date, h.clinic_id, h.provider_id, h.slot_time;
