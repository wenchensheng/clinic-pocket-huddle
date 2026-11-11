-- Daily clinic KPIs (one row per clinic per working day). Feeds the "Yesterday" cards.
--   no_show_rate          = no-shows / (completed + no-shows)            target <= 12%
--   video_fallback_rate   = completed video visits that dropped to audio  target <= 10%
--                           / completed video visits
--   provider_utilization  = completed visits / template slots           target >= 78%
--   days_to_next_avail    = average lead time of routine (non-acute) in-person visits
--                           BOOKED that day: how far out the next bookable slot was.
--                           target <= 14 days
-- Only days up to meta.data_end (the last day with known outcomes) are included.
DROP VIEW IF EXISTS kpi_daily;
CREATE VIEW kpi_daily AS
WITH capacity AS (
    SELECT clinic_id, slot_date AS d, COUNT(*) AS template_slots
    FROM slots GROUP BY clinic_id, slot_date
),
visits AS (
    SELECT clinic_id, appt_date AS d,
           SUM(status <> 'cancelled')                                   AS booked,
           SUM(status = 'completed')                                    AS completed,
           SUM(status = 'no_show')                                      AS no_shows,
           SUM(status = 'completed' AND modality <> 'in_person')        AS completed_virtual,
           SUM(status = 'completed' AND modality = 'video')             AS completed_video,
           SUM(video_fallback_to_audio)                                 AS video_fallbacks
    FROM appointments GROUP BY clinic_id, appt_date
),
bookings AS (
    SELECT clinic_id, booked_date AS d,
           AVG(lead_days) AS days_to_next_avail,
           COUNT(*)       AS routine_inperson_bookings
    FROM appointments
    WHERE modality = 'in_person' AND visit_type <> 'acute'
    GROUP BY clinic_id, booked_date
)
SELECT c.clinic_id, c.d AS kpi_date, c.template_slots,
       v.booked, v.completed, v.no_shows, v.completed_virtual, v.completed_video, v.video_fallbacks,
       1.0 * v.no_shows / NULLIF(v.completed + v.no_shows, 0)    AS no_show_rate,
       1.0 * v.video_fallbacks / NULLIF(v.completed_video, 0)     AS video_fallback_rate,
       1.0 * v.completed / c.template_slots                        AS provider_utilization,
       1.0 * v.completed_virtual / NULLIF(v.completed, 0)         AS virtual_share,
       b.days_to_next_avail, b.routine_inperson_bookings
FROM capacity c
JOIN visits v USING (clinic_id, d)
LEFT JOIN bookings b USING (clinic_id, d)
WHERE c.d <= (SELECT value FROM meta WHERE key = 'data_end');
