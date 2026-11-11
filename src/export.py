"""Export compact JSON for the static phone app (docs/data/). Every number the app shows is computed here or in sql/."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

import actions
import db
from generate import DATA_END

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "data"
DEMO_START = "2025-10-01"  # demo "today" can be any working day from here to DATA_END (all in the model holdout)
HISTORY_START = "2025-06-30"  # weekly trends / 4-week averages need history before the demo window
TARGETS = {  # also documented in sql/kpi_daily.sql
    "completed": {"label": "Completed visits", "dir": "up", "fmt": "int"},
    "no_show_rate": {"label": "No-show rate", "dir": "down", "fmt": "pct", "target": 0.12},
    "video_fallback_rate": {"label": "Video → audio fallback", "dir": "down", "fmt": "pct", "target": 0.10},
    "provider_utilization": {"label": "Provider utilization", "dir": "up", "fmt": "pct", "target": 0.78},
    "days_to_next_avail": {"label": "Days to next available", "dir": "down", "fmt": "days", "target": 14.0},
}
UTIL_TARGET = TARGETS["provider_utilization"]["target"]
APPT_COLS = ["time", "prov", "patient", "age", "payer", "mod", "type", "lead", "prior_ns", "p", "tier", "action", "outcome"]


def pooled(rows: pd.DataFrame) -> dict:
    """Pool sums across days so rates are not averages of small daily rates."""
    s = rows[["template_slots", "completed", "no_shows", "completed_video", "video_fallbacks", "routine_inperson_bookings"]].sum()
    dna = (rows.days_to_next_avail * rows.routine_inperson_bookings).sum()
    return {
        "completed": float(rows.completed.mean()),
        "no_show_rate": float(s.no_shows / max(s.completed + s.no_shows, 1)),
        "video_fallback_rate": float(s.video_fallbacks / max(s.completed_video, 1)),
        "provider_utilization": float(s.completed / max(s.template_slots, 1)),
        "days_to_next_avail": float(dna / s.routine_inperson_bookings) if s.routine_inperson_bookings else None,
    }


def yesterday_block(daily: pd.DataFrame, demo_date: str) -> dict:
    prior = daily[daily.kpi_date < demo_date]
    y = prior.iloc[-1]
    window = prior.iloc[-21:-1]  # the 20 working days (4 weeks) before yesterday
    cur = pooled(prior.iloc[[-1]])
    avg = pooled(window)
    tgt = {k: v.get("target") for k, v in TARGETS.items()}
    tgt["completed"] = round(UTIL_TARGET * int(y.template_slots))  # capacity-based target for that day
    r = lambda v: None if v is None or pd.isna(v) else round(float(v), 4)
    return {"date": y.kpi_date, "template_slots": int(y.template_slots),
            "kpis": {k: {"value": r(cur[k]), "target": r(tgt[k]), "avg4w": r(avg[k])} for k in TARGETS}}


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    con = db.connect()
    clinics = pd.read_sql("SELECT * FROM clinics ORDER BY clinic_id", con)
    providers = pd.read_sql("SELECT * FROM providers ORDER BY provider_id", con)
    metrics = json.loads((ROOT / "reports" / "model_metrics.json").read_text())

    sched = pd.read_sql(
        """SELECT a.appt_id, a.clinic_id, a.provider_id, a.appt_date, a.slot_time, a.patient_id, a.modality, a.visit_type,
                  a.lead_days, a.status, p.age_band, p.payer, r.p_no_show, r.risk_tier
           FROM appointments a JOIN patients p USING (patient_id) JOIN risk_scores r USING (appt_id)
           WHERE a.appt_date BETWEEN ? AND ? ORDER BY a.clinic_id, a.appt_date, a.slot_time, a.provider_id""",
        con, params=(DEMO_START, DATA_END))
    prior = db.query(con, "model_features.sql")[["appt_id", "prior_no_shows_365d"]]
    sched = sched.merge(prior, on="appt_id", how="left")
    daily_all = pd.read_sql("SELECT * FROM kpi_daily WHERE kpi_date >= ? ORDER BY clinic_id, kpi_date", con,
                            params=("2025-05-01",))
    weekly = db.query(con, "kpi_weekly.sql").merge(db.query(con, "no_show_by_modality_weekly.sql"), on=["clinic_id", "week_start"])
    weekly = weekly[weekly.week_start >= HISTORY_START]
    prov_idx = {p: i for i, p in enumerate(providers.provider_id)}

    demo_dates = sorted(sched.appt_date.unique())
    total_actions: dict[str, int] = {}
    for c in clinics.itertuples():
        days, daily = {}, daily_all[daily_all.clinic_id == c.clinic_id].reset_index(drop=True)
        csched = sched[sched.clinic_id == c.clinic_id]
        for d in demo_dates:  # every network working day, even if this clinic has no sessions that day
            g = csched[csched.appt_date == d].reset_index(drop=True)
            booked = g[g.status != "cancelled"].copy()
            booked["action"] = actions.suggest_actions(booked) if len(booked) else pd.Series(dtype=object)
            for k, v in booked.action.value_counts().items():
                total_actions[k] = total_actions.get(k, 0) + int(v)
            open_slots = db.query(con, "open_slots.sql", clinic_id=c.clinic_id, slot_date=d)
            n_slots = len(booked) + len(open_slots)
            rows = [[r.slot_time, prov_idx[r.provider_id], r.patient_id, r.age_band, r.payer, r.modality, r.visit_type,
                     int(r.lead_days), int(r.prior_no_shows_365d), round(float(r.p_no_show), 3), r.risk_tier, r.action, r.status]
                    for r in booked.itertuples()]
            days[d] = {
                "summary": {
                    "template_slots": n_slots, "booked": len(booked), "open": len(open_slots),
                    "virtual_share": round(float((booked.modality != "in_person").mean()), 4) if len(booked) else 0.0,
                    "mods": {m: int((booked.modality == m).sum()) for m in ("in_person", "video", "audio")},
                    "expected_no_shows": round(float(booked.p_no_show.sum()), 1),
                    "tiers": {t: int((booked.risk_tier == t).sum()) for t in ("high", "medium", "low")},
                    "cancelled": int((g.status == "cancelled").sum()),
                },
                "appts": rows,
                "open_slots": actions.open_slot_suggestions(open_slots),
                "yesterday": yesterday_block(daily, d),
            }
        w = weekly[weekly.clinic_id == c.clinic_id].drop(columns="clinic_id")
        out = {"clinic_id": c.clinic_id, "appt_cols": APPT_COLS, "days": days,
               "weekly": {col: [None if pd.isna(v) else (round(float(v), 4) if isinstance(v, (float, np.floating)) else v)
                                for v in w[col]] for col in w.columns}}
        (OUT / f"clinic_{c.clinic_id}.json").write_text(json.dumps(out, separators=(",", ":")))

    meta = {
        "synthetic": True,
        "data_end": DATA_END, "demo_dates": demo_dates, "default_date": demo_dates[-1],
        "clinics": clinics.to_dict(orient="records"),
        "providers": providers[["provider_id", "clinic_id", "provider_name", "role"]].to_dict(orient="records"),
        "targets": TARGETS, "action_text": actions.ACTION_TEXT,
        "model": {k: metrics[k] for k in ("auc_holdout", "auc_lead_time_only", "brier_holdout", "brier_baseline_holdout",
                                         "base_rate_holdout", "mean_predicted_holdout", "tier_cutoffs", "tiers_holdout",
                                         "high_tier_lift", "holdout_period", "n_holdout")}
                 | {"top_factors": metrics["odds_ratios"][:8]},
        "companion_url": "https://wenchensheng.github.io/hybrid-clinic-kpi-dashboard/",
        "repo_url": "https://github.com/wenchensheng/clinic-pocket-huddle",
    }
    (OUT / "meta.json").write_text(json.dumps(meta, indent=1) + "\n")
    (ROOT / "reports" / "action_counts.json").write_text(json.dumps(
        {"demo_window": [DEMO_START, DATA_END], "actions": dict(sorted(total_actions.items()))}, indent=2) + "\n")
    size = sum(p.stat().st_size for p in OUT.glob("*.json"))
    print(f"[export] {len(demo_dates)} demo dates x {len(clinics)} clinics -> {OUT.relative_to(ROOT)} ({size / 1024:.0f} KB); actions {total_actions}")


if __name__ == "__main__":
    main()
