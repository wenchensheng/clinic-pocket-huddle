"""Explainable no-show risk model: logistic regression on features known at the morning huddle.

Time-based split (no shuffling, so the evaluation mimics real use):
  warm-up  Jan-Mar 2024  only builds patient history; not used for fitting
  train    Apr 2024 - Jun 2025
  holdout  Jul 2025 - Dec 2025  (the app's demo dates all fall here, so on-screen scores are out-of-sample)

Risk tiers use cut points from the TRAINING score distribution: top 10% = high, next 20% = medium.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss, log_loss, roc_auc_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder

import db

ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "reports"
TRAIN_START, HOLDOUT_START = "2024-04-01", "2025-07-01"
HIGH_Q, MED_Q = 0.90, 0.70

NUMERIC = ["lead_weeks", "prior_no_shows", "prior_visits"]
CATEGORICAL = ["modality", "age_band", "payer", "visit_type", "rurality", "clinic_id"]
REFERENCE = {  # dropped level for each one-hot group, so each coefficient reads "vs reference"
    "modality": "in_person", "age_band": "45-64", "payer": "Commercial",
    "visit_type": "chronic_followup", "rurality": "Urban", "clinic_id": "C01",
}
PRETTY_COL = {"modality": "Modality", "age_band": "Age band", "payer": "Payer", "visit_type": "Visit type",
              "rurality": "Patient rurality", "clinic_id": "Clinic"}
PRETTY = {"in_person": "in-person", "audio": "audio-only", "video": "video", "chronic_followup": "chronic follow-up",
          "new_patient": "new patient", "C01": "C01 Harborside", "C02": "C02 Maple Grove", "C03": "C03 Eastbrook",
          "C04": "C04 Pine Hollow", "C05": "C05 Riverbend", "C06": "C06 Cedar Ridge"}
LABELS = {
    "lead_weeks": "Booking lead time (per week, capped at 8)",
    "prior_no_shows": "Prior no-shows in last 365 days (per no-show, capped at 3)",
    "prior_visits": "Prior scheduled visits in last 365 days (per visit, capped at 12)",
}


def load_features(con) -> pd.DataFrame:
    f = db.query(con, "model_features.sql")
    f["lead_weeks"] = np.minimum(f.lead_days, 56) / 7.0
    f["prior_no_shows"] = np.minimum(f.prior_no_shows_365d, 3)
    f["prior_visits"] = np.minimum(f.prior_visits_365d, 12)
    f["split"] = np.select([f.appt_date < TRAIN_START, f.appt_date < HOLDOUT_START], ["warmup", "train"], "holdout")
    return f


def make_pipeline() -> Pipeline:
    enc = OneHotEncoder(drop=[REFERENCE[c] for c in CATEGORICAL], handle_unknown="ignore", sparse_output=False)
    pre = ColumnTransformer([("num", "passthrough", NUMERIC), ("cat", enc, CATEGORICAL)])
    return Pipeline([("pre", pre), ("lr", LogisticRegression(C=1.0, max_iter=2000))])


def calibration_table(y: np.ndarray, p: np.ndarray, bins: int = 10) -> pd.DataFrame:
    q = pd.qcut(p, bins, labels=False, duplicates="drop")
    t = pd.DataFrame({"bin": q + 1, "y": y, "p": p}).groupby("bin").agg(n=("y", "size"), mean_predicted=("p", "mean"), observed=("y", "mean"))
    return t.reset_index()


def odds_ratios(pipe: Pipeline) -> pd.DataFrame:
    names = pipe.named_steps["pre"].get_feature_names_out()
    coef = pipe.named_steps["lr"].coef_[0]
    rows = []
    for n, b in zip(names, coef):
        kind, raw = n.split("__", 1)
        if kind == "num":
            label = LABELS[raw]
        else:
            col = next(c for c in CATEGORICAL if raw.startswith(c + "_"))
            val = raw[len(col) + 1:]
            label = f"{PRETTY_COL[col]}: {PRETTY.get(val, val)} (vs {PRETTY.get(REFERENCE[col], REFERENCE[col])})"
        rows.append({"feature": raw, "label": label, "coef": round(float(b), 4), "odds_ratio": round(float(np.exp(b)), 3)})
    return pd.DataFrame(rows).sort_values("coef", ascending=False, key=abs).reset_index(drop=True)


def auc_of(cols: list[str], tr: pd.DataFrame, ho: pd.DataFrame) -> float:
    cat = [c for c in cols if c in CATEGORICAL]
    pre = ColumnTransformer([("num", "passthrough", [c for c in cols if c in NUMERIC])]
                            + ([("cat", OneHotEncoder(handle_unknown="ignore"), cat)] if cat else []))
    m = Pipeline([("pre", pre), ("lr", LogisticRegression(max_iter=2000))]).fit(tr[cols], tr.is_no_show)
    return float(roc_auc_score(ho.is_no_show, m.predict_proba(ho[cols])[:, 1]))


def tier(p: np.ndarray, hi: float, med: float) -> np.ndarray:
    return np.where(p >= hi, "high", np.where(p >= med, "medium", "low"))


def run(con=None) -> dict:
    own = con is None
    con = con or db.connect()
    f = load_features(con)
    tr, ho = f[f.split == "train"], f[f.split == "holdout"]
    X = NUMERIC + CATEGORICAL
    pipe = make_pipeline().fit(tr[X], tr.is_no_show)
    f["p_no_show"] = pipe.predict_proba(f[X])[:, 1]
    p_tr, p_ho = f.loc[tr.index, "p_no_show"].to_numpy(), f.loc[ho.index, "p_no_show"].to_numpy()
    hi, med = float(np.quantile(p_tr, HIGH_Q)), float(np.quantile(p_tr, MED_Q))
    f["risk_tier"] = tier(f.p_no_show.to_numpy(), hi, med)

    y_ho = ho.is_no_show.to_numpy()
    tiers_ho = f.loc[ho.index].groupby("risk_tier").agg(appointments=("is_no_show", "size"), mean_predicted=("p_no_show", "mean"),
                                                        observed_no_show_rate=("is_no_show", "mean"))
    tiers_ho = tiers_ho.reindex(["high", "medium", "low"]).reset_index()
    tiers_ho["share_of_appointments"] = tiers_ho.appointments / tiers_ho.appointments.sum()
    tiers_ho["share_of_no_shows"] = [(f.loc[ho.index].query("risk_tier == @t").is_no_show.sum()) / y_ho.sum() for t in tiers_ho.risk_tier]
    base = float(y_ho.mean())
    metrics = {
        "n_train": int(len(tr)), "n_holdout": int(len(ho)),
        "train_period": [TRAIN_START, str(tr.appt_date.max())], "holdout_period": [HOLDOUT_START, str(ho.appt_date.max())],
        "base_rate_train": round(float(tr.is_no_show.mean()), 4), "base_rate_holdout": round(base, 4),
        "auc_holdout": round(float(roc_auc_score(y_ho, p_ho)), 4),
        "auc_train": round(float(roc_auc_score(tr.is_no_show, p_tr)), 4),
        "brier_holdout": round(float(brier_score_loss(y_ho, p_ho)), 4),
        "brier_baseline_holdout": round(float(brier_score_loss(y_ho, np.full_like(p_ho, tr.is_no_show.mean()))), 4),
        "log_loss_holdout": round(float(log_loss(y_ho, p_ho)), 4),
        "mean_predicted_holdout": round(float(p_ho.mean()), 4),
        "auc_lead_time_only": round(auc_of(["lead_weeks"], tr, ho), 4),
        "auc_prior_no_shows_only": round(auc_of(["prior_no_shows"], tr, ho), 4),
        "auc_modality_only": round(auc_of(["modality"], tr, ho), 4),
        "tier_cutoffs": {"high": round(hi, 4), "medium": round(med, 4)},
        "tiers_holdout": tiers_ho.round(4).to_dict(orient="records"),
        "high_tier_lift": round(float(tiers_ho.loc[0, "observed_no_show_rate"]) / base, 2),
        "calibration_holdout": calibration_table(y_ho, p_ho).round(4).to_dict(orient="records"),
        "odds_ratios": odds_ratios(pipe).to_dict(orient="records"),
        "intercept": round(float(pipe.named_steps["lr"].intercept_[0]), 4),
    }
    con.execute("DELETE FROM risk_scores")
    con.executemany("INSERT INTO risk_scores VALUES (?,?,?,?)",
                    f[["appt_id", "p_no_show", "risk_tier", "split"]].itertuples(index=False, name=None))
    con.commit()
    REPORTS.mkdir(exist_ok=True)
    (REPORTS / "model_metrics.json").write_text(json.dumps(metrics, indent=2) + "\n")
    write_model_card(metrics)
    print(f"[model] holdout AUC {metrics['auc_holdout']:.3f} (lead-time only {metrics['auc_lead_time_only']:.3f}), "
          f"Brier {metrics['brier_holdout']:.4f} vs {metrics['brier_baseline_holdout']:.4f} baseline, "
          f"high tier no-show {tiers_ho.loc[0, 'observed_no_show_rate']:.1%} vs {base:.1%} overall")
    if own:
        con.close()
    return metrics


def write_model_card(m: dict) -> None:
    pct = lambda x: f"{100 * x:.1f}%"
    lines = [
        "# Model card: no-show risk (logistic regression)", "",
        "_Generated by `python run_all.py`. All data is synthetic._", "",
        "## Use", "Rank today's scheduled appointments by no-show risk so the clinic manager can target reminder calls, "
        "offer a video visit, or double-book a slot at the 8am huddle. It supports a human decision and does not cancel or deny care.", "",
        "## Data and split",
        f"- Train: {m['train_period'][0]} to {m['train_period'][1]} ({m['n_train']:,} scheduled appointments, no-show rate {pct(m['base_rate_train'])})",
        f"- Holdout: {m['holdout_period'][0]} to {m['holdout_period'][1]} ({m['n_holdout']:,} appointments, no-show rate {pct(m['base_rate_holdout'])})",
        "- Time-based split. Jan-Mar 2024 is a warm-up used only to build each patient's prior-visit history.", "",
        "## Holdout performance", "| Metric | Value |", "|---|---|",
        f"| ROC AUC | **{m['auc_holdout']:.3f}** (train {m['auc_train']:.3f}) |",
        f"| AUC, lead time only | {m['auc_lead_time_only']:.3f} |",
        f"| AUC, prior no-shows only | {m['auc_prior_no_shows_only']:.3f} |",
        f"| AUC, modality only | {m['auc_modality_only']:.3f} |",
        f"| Brier score | {m['brier_holdout']:.4f} (predict-the-average baseline {m['brier_baseline_holdout']:.4f}) |",
        f"| Mean predicted vs observed | {pct(m['mean_predicted_holdout'])} vs {pct(m['base_rate_holdout'])} |", "",
        "## Risk tiers on the holdout",
        f"Cut points come from the training scores: high ≥ {pct(m['tier_cutoffs']['high'])}, medium ≥ {pct(m['tier_cutoffs']['medium'])}.", "",
        "| Tier | Share of appointments | Observed no-show rate | Share of all no-shows |", "|---|---|---|---|",
    ]
    for t in m["tiers_holdout"]:
        lines.append(f"| {t['risk_tier'].title()} | {pct(t['share_of_appointments'])} | {pct(t['observed_no_show_rate'])} | {pct(t['share_of_no_shows'])} |")
    lines += ["", "## What drives the score (odds ratios)", "Odds ratio above 1 raises risk; below 1 lowers it. Each is relative to the reference level shown.", "",
              "| Feature | Odds ratio |", "|---|---|"]
    lines += [f"| {o['label']} | {o['odds_ratio']:.2f} |" for o in m["odds_ratios"]]
    lines += ["", "## Calibration (holdout, score deciles)", "| Decile | n | Mean predicted | Observed |", "|---|---|---|---|"]
    lines += [f"| {c['bin']} | {c['n']:,} | {pct(c['mean_predicted'])} | {pct(c['observed'])} |" for c in m["calibration_holdout"]]
    lines += ["", "## Limits",
              "- Trained on synthetic data with known, simulated effects. On real data, retrain, re-check calibration by clinic and payer, and review fairness before use.",
              "- Payer and age band raise scores; actions should add support (reminders, video options), never reduce access.",
              "- Scores are refit offline; the app ships pre-computed scores and does not run the model on the phone.", ""]
    (REPORTS / "model_card.md").write_text("\n".join(lines))


if __name__ == "__main__":
    run()
