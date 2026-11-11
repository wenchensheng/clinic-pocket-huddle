-- Pocket Huddle schema (SQLite). All rows are SYNTHETIC (see src/generate.py).
DROP TABLE IF EXISTS risk_scores;
DROP TABLE IF EXISTS appointments;
DROP TABLE IF EXISTS slots;
DROP TABLE IF EXISTS patients;
DROP TABLE IF EXISTS providers;
DROP TABLE IF EXISTS clinics;
DROP TABLE IF EXISTS meta;

CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);  -- e.g. data_end

CREATE TABLE clinics (
    clinic_id   TEXT PRIMARY KEY,
    clinic_name TEXT NOT NULL,
    short_name  TEXT NOT NULL,
    setting     TEXT NOT NULL CHECK (setting IN ('Urban', 'Suburban', 'Rural'))
);

CREATE TABLE providers (
    provider_id   TEXT PRIMARY KEY,
    clinic_id     TEXT NOT NULL REFERENCES clinics (clinic_id),
    provider_name TEXT NOT NULL,
    role          TEXT NOT NULL CHECK (role IN ('MD', 'NP')),
    slots_per_day INTEGER NOT NULL
);

-- De-identified by design: an ID plus coarse attributes only (no names, DOB, MRN or contact details).
CREATE TABLE patients (
    patient_id     TEXT PRIMARY KEY,
    home_clinic_id TEXT NOT NULL REFERENCES clinics (clinic_id),
    age_band       TEXT NOT NULL,
    rurality       TEXT NOT NULL,
    payer          TEXT NOT NULL
);

-- One row per bookable 30-minute template slot.
CREATE TABLE slots (
    slot_id     TEXT PRIMARY KEY,
    provider_id TEXT NOT NULL REFERENCES providers (provider_id),
    clinic_id   TEXT NOT NULL REFERENCES clinics (clinic_id),
    slot_date   TEXT NOT NULL,
    slot_time   TEXT NOT NULL
);

CREATE TABLE appointments (
    appt_id                 TEXT PRIMARY KEY,
    slot_id                 TEXT NOT NULL REFERENCES slots (slot_id),
    patient_id              TEXT NOT NULL REFERENCES patients (patient_id),
    clinic_id               TEXT NOT NULL REFERENCES clinics (clinic_id),
    provider_id             TEXT NOT NULL REFERENCES providers (provider_id),
    appt_date               TEXT NOT NULL,
    slot_time               TEXT NOT NULL,
    booked_date             TEXT NOT NULL,
    lead_days               INTEGER NOT NULL CHECK (lead_days >= 0),
    visit_type              TEXT NOT NULL,
    modality                TEXT NOT NULL CHECK (modality IN ('in_person', 'video', 'audio')),
    status                  TEXT NOT NULL CHECK (status IN ('completed', 'no_show', 'cancelled')),
    video_fallback_to_audio INTEGER NOT NULL CHECK (video_fallback_to_audio IN (0, 1))
);

-- Written by src/model.py: out-of-sample style scores for every scheduled (non-cancelled) appointment.
CREATE TABLE risk_scores (
    appt_id   TEXT PRIMARY KEY REFERENCES appointments (appt_id),
    p_no_show REAL NOT NULL,
    risk_tier TEXT NOT NULL CHECK (risk_tier IN ('high', 'medium', 'low')),
    split     TEXT NOT NULL CHECK (split IN ('warmup', 'train', 'holdout'))
);

CREATE INDEX ix_appt_patient_date ON appointments (patient_id, appt_date);
CREATE INDEX ix_appt_clinic_date  ON appointments (clinic_id, appt_date);
CREATE INDEX ix_slots_clinic_date ON slots (clinic_id, slot_date);
CREATE INDEX ix_appt_slot        ON appointments (slot_id);
