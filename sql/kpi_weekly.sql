-- Weekly trend KPIs per clinic (week = Monday start). Feeds the "Trends" tab.
-- Rates are recomputed from weekly sums (not averages of daily rates) so small days do not distort them.
SELECT clinic_id,
       date(kpi_date, 'weekday 0', '-6 days')                                   AS week_start,
       SUM(template_slots)                                                       AS template_slots,
       SUM(completed)                                                            AS completed,
       SUM(completed - completed_virtual)                                        AS completed_in_person,
       SUM(completed_video - video_fallbacks)                                    AS completed_video_only,
       SUM(completed_virtual - completed_video + video_fallbacks)                AS completed_audio_delivered,
       1.0 * SUM(no_shows) / NULLIF(SUM(completed + no_shows), 0)               AS no_show_rate,
       1.0 * SUM(completed_virtual) / NULLIF(SUM(completed), 0)                 AS virtual_share,
       1.0 * SUM(completed) / SUM(template_slots)                               AS provider_utilization,
       1.0 * SUM(video_fallbacks) / NULLIF(SUM(completed_video), 0)             AS video_fallback_rate,
       SUM(days_to_next_avail * routine_inperson_bookings)
           / NULLIF(SUM(routine_inperson_bookings), 0)                           AS days_to_next_avail
FROM kpi_daily
GROUP BY clinic_id, week_start
ORDER BY clinic_id, week_start;
