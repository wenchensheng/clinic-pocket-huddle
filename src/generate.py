"""Generate a SYNTHETIC primary-care scheduling dataset for the Pocket Huddle app.

History runs Jan 2024 - Dec 2025 (DATA_END). Template slots and bookings continue to Mar 2026 so that, as of
any date in the history, the forward schedule already exists (this keeps booking-lead KPIs unbiased at the
end of the range). Rows after DATA_END are dropped from every KPI and from the model.

Everything is fictional and produced from a fixed random seed: clinics, providers, patients,
appointment slots and visit outcomes. No real patient or organization data is used.

The clinics (C01-C06, including Riverbend C05) and modalities (in-person, video, audio-only) match
the companion project github.com/wenchensheng/hybrid-clinic-kpi-dashboard. This generator adds what a
morning huddle needs: a slot-level schedule (times per provider), and a per-patient attendance habit so
prior no-shows carry real predictive signal.

Signal baked in on purpose (so the model has something explainable to find):
  * longer booking lead time -> more no-shows
  * patients with past no-shows -> more no-shows (latent per-patient habit)
  * virtual visits (video / audio-only) -> fewer no-shows than in-person
  * Medicaid / self-pay and the 18-44 age band -> somewhat higher no-show risk
  * Riverbend (C05) -> lower fill rate, longer waits, more no-shows and video failures
  * rural and 75+ patients -> more video-to-audio fallbacks
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
SEED = 2026
START, END = "2024-01-01", "2026-03-31"  # slot calendar
DATA_END = "2025-12-31"  # last day with known outcomes; the demo "today" can be any day up to here

CLINICS = pd.DataFrame(
    [
        ("C01", "Harborside Family Medicine", "Harborside", "Urban"),
        ("C02", "Maple Grove Primary Care", "Maple Grove", "Suburban"),
        ("C03", "Eastbrook Internal Medicine", "Eastbrook", "Urban"),
        ("C04", "Pine Hollow Community Health", "Pine Hollow", "Rural"),
        ("C05", "Riverbend Primary Care", "Riverbend", "Suburban"),
        ("C06", "Cedar Ridge Family Health", "Cedar Ridge", "Rural"),
    ],
    columns=["clinic_id", "clinic_name", "short_name", "setting"],
)
# Fictional provider names (no real people).
PROVIDER_NAMES = [
    "Dr. A. Lindqvist", "Dr. M. Okafor", "J. Reyes, NP", "Dr. S. Haddad", "Dr. T. Nguyen", "K. Brennan, NP",
    "Dr. R. Castellano", "Dr. P. Iyer", "L. Moreau, NP", "Dr. E. Whitfield", "Dr. H. Kowalski", "D. Amari, NP",
    "Dr. C. Delacroix", "Dr. N. Petrov", "G. Oyelaran, NP", "Dr. F. Sandoval", "Dr. B. Halvorsen", "W. Achebe, NP",
]
AGE_BANDS = ["0-17", "18-44", "45-64", "65-74", "75+"]
VISIT_TYPES = ["chronic_followup", "acute", "preventive", "new_patient"]
MD_TIMES = [f"{h:02d}:{m:02d}" for h in (8, 9, 10, 11, 13, 14, 15, 16) for m in (0, 30)]  # 16 slots
NP_TIMES = MD_TIMES[:8] + MD_TIMES[8:14]  # 14 slots, NP clinic ends 16:00


def make_providers() -> pd.DataFrame:
    rows, n = [], 0
    for cid in CLINICS.clinic_id:
        for role in ("MD", "MD", "NP"):
            rows.append((f"P{n + 1:02d}", cid, PROVIDER_NAMES[n], role, 16 if role == "MD" else 14))
            n += 1
    return pd.DataFrame(rows, columns=["provider_id", "clinic_id", "provider_name", "role", "slots_per_day"])


def make_patients(rng, per_clinic: int = 2500) -> pd.DataFrame:
    rural_p = {"Urban": 0.05, "Suburban": 0.20, "Rural": 0.75}
    frames = []
    for c in CLINICS.itertuples():
        n = per_clinic
        age = rng.choice(AGE_BANDS, n, p=[0.14, 0.30, 0.28, 0.16, 0.12])
        rural = np.where(rng.random(n) < rural_p[c.setting], "Rural", "Urban")
        senior = np.isin(age, ["65-74", "75+"])
        payer = np.empty(n, dtype=object)
        payer[senior] = rng.choice(["Medicare", "Commercial", "Medicaid"], senior.sum(), p=[0.82, 0.10, 0.08])
        payer[~senior] = rng.choice(["Commercial", "Medicaid", "Self-pay"], (~senior).sum(), p=[0.62, 0.30, 0.08])
        frames.append(pd.DataFrame({"home_clinic_id": c.clinic_id, "age_band": age, "rurality": rural, "payer": payer}))
    p = pd.concat(frames, ignore_index=True)
    p.insert(0, "patient_id", [f"PT{i:05d}" for i in range(1, len(p) + 1)])
    # Latent attendance habit (log-odds). Not exported: the model must learn it from prior no-shows.
    p["_habit"] = rng.normal(0.0, 0.9, len(p))
    return p


def make_slots(rng, providers: pd.DataFrame) -> pd.DataFrame:
    """One row per bookable 30-minute slot. Providers work 4 weekdays, with ~5% PTO/admin days."""
    days = pd.bdate_range(START, END)
    rows = []
    for pr in providers.itertuples():
        day_off = rng.integers(0, 5)
        times = MD_TIMES if pr.role == "MD" else NP_TIMES
        for d in days:
            if d.weekday() == day_off or rng.random() < 0.05:
                continue
            ds = d.strftime("%Y-%m-%d")
            rows.extend((pr.provider_id, pr.clinic_id, ds, t) for t in times)
    s = pd.DataFrame(rows, columns=["provider_id", "clinic_id", "slot_date", "slot_time"])
    s.insert(0, "slot_id", [f"S{i:06d}" for i in range(1, len(s) + 1)])
    return s


def make_appointments(rng, slots: pd.DataFrame, patients: pd.DataFrame) -> pd.DataFrame:
    fill = np.where(slots.clinic_id == "C05", 0.87, 0.94)
    a = slots[rng.random(len(slots)) < fill].reset_index(drop=True).rename(columns={"slot_date": "appt_date"})
    n = len(a)
    a["appt_date"] = pd.to_datetime(a.appt_date)

    w_age = {"0-17": 0.7, "18-44": 0.8, "45-64": 1.1, "65-74": 1.4, "75+": 1.6}
    pid = np.empty(n, dtype=object)
    for cid, idx in a.groupby("clinic_id").groups.items():
        panel = patients[patients.home_clinic_id == cid]
        w = panel.age_band.map(w_age).to_numpy()
        pid[idx] = rng.choice(panel.patient_id.to_numpy(), len(idx), p=w / w.sum())
    a["patient_id"] = pid
    a = a.merge(patients[["patient_id", "age_band", "rurality", "payer", "_habit"]], on="patient_id", how="left")
    setting = a.clinic_id.map(CLINICS.set_index("clinic_id").setting).to_numpy()
    c05 = (a.clinic_id == "C05").to_numpy()
    a["visit_type"] = rng.choice(VISIT_TYPES, n, p=[0.45, 0.25, 0.20, 0.10])

    # modality (same shape as the companion dashboard: virtual share drifts up over time)
    t = ((a.appt_date.dt.year - 2024) * 12 + a.appt_date.dt.month - 1).to_numpy() / 23.0
    winter = a.appt_date.dt.month.isin([12, 1, 2]).to_numpy() * 0.03
    clinic_eff = a.clinic_id.map({"C01": 0.03, "C02": 0.0, "C03": 0.05, "C04": 0.02, "C05": -0.04, "C06": 0.01}).to_numpy()
    type_mult = a.visit_type.map({"chronic_followup": 1.45, "acute": 1.15, "preventive": 0.12, "new_patient": 0.45}).to_numpy()
    is_virtual = rng.random(n) < np.clip((0.21 + 0.06 * t + winter + clinic_eff) * type_mult, 0, 0.85)
    audio_share = pd.Series(setting).map({"Urban": 0.18, "Suburban": 0.25, "Rural": 0.30}).to_numpy()
    audio_share = audio_share + (a.rurality == "Rural").to_numpy() * 0.18 + (a.age_band == "75+").to_numpy() * 0.15
    is_audio = is_virtual & (rng.random(n) < audio_share)
    mod = np.where(~is_virtual, "in_person", np.where(is_audio, "audio", "video"))
    a["modality"] = mod

    # booking lead time (days between booking and visit)
    mean_lead = np.select([mod == "in_person", mod == "video"], [11.0, 4.5], 3.5)
    mean_lead = mean_lead * np.where(c05, np.where(mod == "in_person", 1.75, 1.3), 1.0)
    mean_lead = mean_lead * np.where(setting == "Rural", 1.15, 1.0)
    mean_lead = mean_lead * a.visit_type.map({"chronic_followup": 1.1, "acute": 0.35, "preventive": 1.6, "new_patient": 1.4}).to_numpy()
    lead = np.clip(np.round(rng.gamma(2.0, mean_lead / 2.0)), 0, 90).astype(int)
    a["lead_days"] = lead
    a["booked_date"] = a.appt_date - pd.to_timedelta(lead, unit="D")

    # attendance: logistic model with a latent per-patient habit
    logit = np.select([mod == "in_person", mod == "video"], [-2.85, -3.30], -3.50)
    logit = logit + 0.035 * np.minimum(lead, 45)
    logit = logit + a.payer.map({"Medicaid": 0.45, "Self-pay": 0.35}).fillna(0).to_numpy()
    logit = logit + (a.age_band == "18-44").to_numpy() * 0.25 - (a.age_band == "75+").to_numpy() * 0.15
    logit = logit + ((mod == "in_person") & (a.rurality == "Rural")).to_numpy() * 0.30
    logit = logit + c05 * 0.45 + (a.visit_type == "new_patient").to_numpy() * 0.20 + a._habit.to_numpy()
    p_ns = 1 / (1 + np.exp(-logit))
    p_cancel = 0.05 + (lead > 14) * 0.04
    u = rng.random(n)
    a["status"] = np.where(u < p_cancel, "cancelled", np.where(u < p_cancel + p_ns * (1 - p_cancel), "no_show", "completed"))
    done = (a.status == "completed").to_numpy()

    # video -> audio fallback on completed video visits
    p_fail = pd.Series(setting).map({"Urban": 0.05, "Suburban": 0.08, "Rural": 0.10}).to_numpy()
    p_fail = p_fail + (a.rurality == "Rural").to_numpy() * 0.06 + (a.age_band == "75+").to_numpy() * 0.06 + c05 * 0.05 - 0.02 * t
    a["video_fallback_to_audio"] = (done & (mod == "video") & (rng.random(n) < p_fail)).astype(int)

    a = a.sort_values(["appt_date", "clinic_id", "provider_id", "slot_time"]).reset_index(drop=True)
    a.insert(0, "appt_id", [f"A{i:06d}" for i in range(1, len(a) + 1)])
    for c in ("appt_date", "booked_date"):
        a[c] = a[c].dt.strftime("%Y-%m-%d")
    cols = ["appt_id", "slot_id", "patient_id", "clinic_id", "provider_id", "appt_date", "slot_time", "booked_date",
            "lead_days", "visit_type", "modality", "status", "video_fallback_to_audio"]
    return a[cols]


def generate(seed: int = SEED) -> dict[str, pd.DataFrame]:
    rng = np.random.default_rng(seed)
    providers = make_providers()
    patients = make_patients(rng)
    slots = make_slots(rng, providers)
    appts = make_appointments(rng, slots, patients)
    return {
        "clinics": CLINICS,
        "providers": providers,
        "patients": patients.drop(columns="_habit"),
        "slots": slots,
        "appointments": appts,
    }


def main(out_dir: Path = RAW) -> dict[str, pd.DataFrame]:
    out_dir.mkdir(parents=True, exist_ok=True)
    tables = generate()
    for name, df in tables.items():
        df.to_csv(out_dir / f"{name}.csv", index=False)
    a = tables["appointments"]
    print(f"[generate] SYNTHETIC data -> {out_dir.relative_to(ROOT)}: {len(tables['patients']):,} patients, "
          f"{len(tables['providers'])} providers, {len(tables['slots']):,} slots, {len(a):,} appointments")
    return tables


if __name__ == "__main__":
    main()
