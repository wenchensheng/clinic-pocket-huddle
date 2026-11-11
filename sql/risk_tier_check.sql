-- Sanity check on the model: observed no-show rate by predicted risk tier on the HOLDOUT period.
SELECT r.risk_tier,
       COUNT(*)                                   AS appointments,
       ROUND(AVG(r.p_no_show), 4)                  AS mean_predicted,
       ROUND(AVG(a.status = 'no_show'), 4)         AS observed_no_show_rate
FROM risk_scores r
JOIN appointments a USING (appt_id)
WHERE r.split = 'holdout'
GROUP BY r.risk_tier
ORDER BY CASE r.risk_tier WHEN 'high' THEN 1 WHEN 'medium' THEN 2 ELSE 3 END;
