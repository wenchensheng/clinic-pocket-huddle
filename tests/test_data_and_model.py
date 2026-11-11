import json
import sqlite3
from pathlib import Path

import numpy as np
import pandas as pd

import actions
import generate

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "data" / "processed" / "huddle.db"


def metrics():
    return json.loads((ROOT / "reports" / "model_metrics.json").read_text())


def test_generator_is_deterministic_and_deidentified():
    a, b = generate.generate(), generate.generate()
    pd.testing.assert_frame_equal(a["appointments"], b["appointments"])
    # Patients carry only an ID and coarse attributes: no names, birth dates, addresses or contact fields.
    assert list(a["patients"].columns) == ["patient_id", "home_clinic_id", "age_band", "rurality", "payer"]
    assert set(a["clinics"].clinic_id) == {"C01", "C02", "C03", "C04", "C05", "C06"}
    assert set(a["appointments"].modality) == {"in_person", "video", "audio"}


def test_each_slot_holds_at_most_one_active_booking():
    con = sqlite3.connect(DB)
    dup = con.execute("SELECT COUNT(*) FROM (SELECT slot_id FROM appointments GROUP BY slot_id HAVING COUNT(*) > 1)").fetchone()[0]
    assert dup == 0


def test_prior_no_show_feature_has_no_leakage():
    """SQL window feature must equal a pandas recount using only EARLIER dates within 365 days."""
    con = sqlite3.connect(DB)
    f = pd.read_sql((ROOT / "sql" / "model_features.sql").read_text(), con)
    sample = f[f.prior_visits_365d > 3].sample(300, random_state=0)
    hist = f.assign(d=pd.to_datetime(f.appt_date))
    for r in sample.itertuples():
        d = pd.Timestamp(r.appt_date)
        h = hist[(hist.patient_id == r.patient_id) & (hist.d < d) & (hist.d >= d - pd.Timedelta(days=365))]
        assert r.prior_no_shows_365d == h.is_no_show.sum()
        assert r.prior_visits_365d == len(h)


def test_model_beats_baselines_and_is_calibrated():
    m = metrics()
    assert m["auc_holdout"] > 0.65
    assert m["auc_holdout"] > max(m["auc_lead_time_only"], m["auc_prior_no_shows_only"], m["auc_modality_only"])
    assert m["brier_holdout"] < m["brier_baseline_holdout"]
    assert abs(m["mean_predicted_holdout"] - m["base_rate_holdout"]) < 0.01
    rates = [t["observed_no_show_rate"] for t in m["tiers_holdout"]]
    assert rates == sorted(rates, reverse=True), "high > medium > low on the holdout"
    odds = {o["feature"]: o["odds_ratio"] for o in m["odds_ratios"]}
    assert odds["prior_no_shows"] > 1 and odds["lead_weeks"] > 1 and odds["modality_video"] < 1 and odds["modality_audio"] < 1


def test_action_rules():
    day = pd.DataFrame({
        "provider_id": ["P1"] * 5 + ["P2"],
        "slot_time": ["08:00", "08:30", "09:00", "09:30", "10:00", "13:00"],
        "p_no_show": [0.45, 0.40, 0.35, 0.30, 0.10, 0.30],
        "risk_tier": ["high", "high", "high", "high", "low", "high"],
        "modality": ["in_person", "in_person", "video", "in_person", "in_person", "in_person"],
        "visit_type": ["chronic_followup", "preventive", "acute", "acute", "acute", "new_patient"],
    })
    act = actions.suggest_actions(day)
    assert act[0] == "double_book"  # P1 morning: 1.6 expected no-shows -> overbook the riskiest slot
    assert act[1] == "reminder_call"  # preventive visits are not switched to video
    assert act[2] == "reminder_call"  # already virtual
    assert act[3] == "offer_video"
    assert act[4] == "none"
    assert act[5] == "reminder_call"  # P2 afternoon has only 0.3 expected
    assert (act == "double_book").sum() == 1
