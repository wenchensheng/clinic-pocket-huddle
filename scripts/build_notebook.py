"""Write notebooks/model_evaluation.ipynb from code (so the notebook source stays reviewable). run_all.py executes it."""
from __future__ import annotations

from pathlib import Path

import nbformat as nbf

OUT = Path(__file__).resolve().parents[1] / "notebooks" / "model_evaluation.ipynb"
cells = []
md = lambda s: cells.append(nbf.v4.new_markdown_cell(s.strip()))
code = lambda s: cells.append(nbf.v4.new_code_cell(s.strip()))

md("""
# No-show risk model: evaluation for the Pocket Huddle app

**Business question.** At the 8am huddle a clinic manager can make only a handful of calls. Which of today's appointments
are most likely to be missed, and is the score good enough to act on (reminder call, offer a video visit, or double-book)?

> **Data note.** Every clinic, provider, patient and visit here is **synthetic**, created by the seeded generator in
> `src/generate.py`. Nothing describes real people or organizations.

This notebook reads the SQLite database and model outputs built by `python run_all.py`. Every number below is computed in the cells.
""")
code("""
import json, sqlite3, sys
from pathlib import Path

import matplotlib.pyplot as plt
import matplotlib.ticker as mtick
import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score, roc_curve

ROOT = Path.cwd().parent if Path.cwd().name == "notebooks" else Path.cwd()
sys.path.insert(0, str(ROOT / "src"))
import db, model

IMG = ROOT / "images"
plt.rcParams.update({"figure.dpi": 110, "axes.spines.top": False, "axes.spines.right": False, "axes.grid": True,
                     "grid.alpha": .25, "font.size": 10})
TEAL, ORANGE, PURPLE, GREY = "#0f766e", "#c2410c", "#6d5bd0", "#9aa9a7"
con = db.connect(ROOT / "data" / "processed" / "huddle.db")
metrics = json.loads((ROOT / "reports" / "model_metrics.json").read_text())
f = model.load_features(con).merge(pd.read_sql("SELECT appt_id, p_no_show, risk_tier FROM risk_scores", con), on="appt_id")
ho = f[f.split == "holdout"]
print(f"{len(f):,} scheduled appointments | train {metrics['n_train']:,} | holdout {metrics['n_holdout']:,} "
      f"({metrics['holdout_period'][0]} to {metrics['holdout_period'][1]})")
""")
md("""
## 1. What predicts a no-show? (training period)
Simple cuts before any modelling. These are the patterns a manager would recognise: long waits, a history of missed visits, and in-person visits.
""")
code("""
tr = f[f.split == "train"]
bands = pd.cut(tr.lead_days, [-1, 3, 7, 14, 28, 200], labels=["0-3", "4-7", "8-14", "15-28", "29+"])
fig, ax = plt.subplots(1, 3, figsize=(11, 3.2), sharey=True)
tr.groupby(bands, observed=True).is_no_show.mean().plot.bar(ax=ax[0], color=TEAL, rot=0, title="By booking lead time (days)")
tr.groupby(tr.prior_no_shows_365d.clip(upper=3)).is_no_show.mean().rename(index={3: "3+"}).plot.bar(ax=ax[1], color=ORANGE, rot=0, title="By prior no-shows (365 days)")
tr.groupby("modality").is_no_show.mean().reindex(["in_person", "video", "audio"]).plot.bar(ax=ax[2], color=[TEAL, PURPLE, "#d0782a"], rot=0, title="By modality")
for a in ax: a.yaxis.set_major_formatter(mtick.PercentFormatter(1.0)); a.set_xlabel("")
ax[0].set_ylabel("No-show rate")
plt.tight_layout(); plt.savefig(IMG / "model_drivers.png", bbox_inches="tight"); plt.show()
""")
md("""
## 2. Discrimination on the holdout (Jul to Dec 2025)
The model was fit on April 2024 to June 2025 only. ROC AUC shows how well it ranks a no-show above an attended visit.
Single-feature baselines show what the combined model adds.
""")
code("""
fpr, tpr, _ = roc_curve(ho.is_no_show, ho.p_no_show)
fpr_l, tpr_l, _ = roc_curve(ho.is_no_show, ho.lead_days)
fig, ax = plt.subplots(figsize=(4.6, 4.2))
ax.plot(fpr, tpr, color=TEAL, lw=2.2, label=f"Logistic model (AUC {metrics['auc_holdout']:.3f})")
ax.plot(fpr_l, tpr_l, color=GREY, lw=1.6, label=f"Lead time only (AUC {roc_auc_score(ho.is_no_show, ho.lead_days):.3f})")
ax.plot([0, 1], [0, 1], ls=":", color="k", lw=1)
ax.set(xlabel="False positive rate", ylabel="True positive rate", title="ROC curve, holdout")
ax.legend(loc="lower right", fontsize=8.5)
plt.tight_layout(); plt.savefig(IMG / "model_roc.png", bbox_inches="tight"); plt.show()
pd.Series({k: metrics[k] for k in ["auc_holdout", "auc_train", "auc_lead_time_only", "auc_prior_no_shows_only", "auc_modality_only",
                                   "brier_holdout", "brier_baseline_holdout", "log_loss_holdout"]}).to_frame("value")
""")
md("""
## 3. Calibration: can a manager trust "30%" to mean about 3 in 10?
Expected no-shows on the Today screen are the sum of these probabilities, so calibration matters as much as ranking.
""")
code("""
cal = pd.DataFrame(metrics["calibration_holdout"])
fig, ax = plt.subplots(figsize=(4.6, 4.2))
ax.plot([0, .45], [0, .45], ls=":", color="k", lw=1, label="Perfect calibration")
ax.plot(cal.mean_predicted, cal.observed, "o-", color=TEAL, lw=2, label="Holdout deciles")
ax.xaxis.set_major_formatter(mtick.PercentFormatter(1.0)); ax.yaxis.set_major_formatter(mtick.PercentFormatter(1.0))
ax.set(xlabel="Mean predicted no-show", ylabel="Observed no-show", title="Calibration, holdout")
ax.legend(fontsize=8.5)
plt.tight_layout(); plt.savefig(IMG / "model_calibration.png", bbox_inches="tight"); plt.show()
cal.assign(gap_pts=(cal.mean_predicted - cal.observed) * 100).round(3)
""")
md("""
## 4. Risk tiers and cumulative gains
Tier cut points come from the training scores (top 10% = high, next 20% = medium). The gains curve answers the
huddle question directly: if the team contacts the riskiest X% of appointments, what share of no-shows do they reach?
""")
code("""
tiers = pd.DataFrame(metrics["tiers_holdout"])
order = ho.sort_values("p_no_show", ascending=False)
reach = order.is_no_show.cumsum().to_numpy() / order.is_no_show.sum()
share = np.arange(1, len(order) + 1) / len(order)
fig, ax = plt.subplots(1, 2, figsize=(10, 3.6))
ax[0].bar(tiers.risk_tier.str.title(), tiers.observed_no_show_rate, color=[ORANGE, "#b45309", GREY])
ax[0].axhline(metrics["base_rate_holdout"], color="k", ls=":", lw=1)
ax[0].text(2.4, metrics["base_rate_holdout"] + .005, "overall", ha="right", fontsize=8.5)
ax[0].yaxis.set_major_formatter(mtick.PercentFormatter(1.0, decimals=0)); ax[0].set_title("Observed no-show rate by tier (holdout)")
ax[1].plot(share, reach, color=TEAL, lw=2.2, label="Model ranking"); ax[1].plot([0, 1], [0, 1], ls=":", color="k", lw=1, label="Random")
for q in (0.10, 0.30):
    r = reach[int(q * len(reach)) - 1]
    ax[1].scatter([q], [r], color=ORANGE, zorder=3); ax[1].annotate(f"top {q:.0%} -> {r:.0%} of no-shows", (q, r), (q + .05, r - .07), fontsize=8.5)
ax[1].xaxis.set_major_formatter(mtick.PercentFormatter(1.0)); ax[1].yaxis.set_major_formatter(mtick.PercentFormatter(1.0))
ax[1].set(xlabel="Share of appointments contacted (riskiest first)", ylabel="Share of no-shows reached", title="Cumulative gains (holdout)")
ax[1].legend(fontsize=8.5, loc="lower right")
plt.tight_layout(); plt.savefig(IMG / "model_tiers_gains.png", bbox_inches="tight"); plt.show()
tiers.round(3)
""")
md("""
## 5. Explaining the score: odds ratios
Logistic regression keeps the model auditable. An odds ratio of 1.7 for prior no-shows means each past no-show multiplies the odds of missing this visit by about 1.7, holding the rest constant.
""")
code("""
orr = pd.DataFrame(metrics["odds_ratios"]).sort_values("odds_ratio")
fig, ax = plt.subplots(figsize=(8, 6))
ax.barh(orr.label, orr.odds_ratio - 1, left=1, color=[ORANGE if v > 1 else TEAL for v in orr.odds_ratio])
ax.axvline(1, color="k", lw=1); ax.set_xscale("log")
ax.set_xticks([0.4, 0.5, 0.75, 1, 1.5, 2]); ax.xaxis.set_major_formatter(mtick.FormatStrFormatter("%g")); ax.xaxis.set_minor_formatter(mtick.NullFormatter())
ax.set(xlabel="Odds ratio (log scale)", title="What raises (orange) or lowers (teal) no-show risk")
plt.tight_layout(); plt.savefig(IMG / "model_odds_ratios.png", bbox_inches="tight"); plt.show()
orr.sort_values("odds_ratio", ascending=False)[["label", "odds_ratio"]].reset_index(drop=True)
""")
md("""
## 6. Does it hold up for each clinic and payer?
A quick fairness and stability check. Ranking should work in every group, and calibration gaps should be small. Payer raises
scores, so the app's actions are supportive (reminders, video, transport) and never remove access.
""")
code("""
def by(col):
    g = ho.groupby(col)
    return pd.DataFrame({"appointments": g.size(), "observed": g.is_no_show.mean(), "predicted": g.p_no_show.mean(),
                         "auc": g.apply(lambda x: roc_auc_score(x.is_no_show, x.p_no_show), include_groups=False)}).round(3)
display(by("clinic_id")); display(by("payer"))
""")
md("""
## 7. What the huddle gets: actions in the app's demo window (Oct to Dec 2025)
Rules live in `src/actions.py`: high risk gets a call (offer video when the visit type allows), medium gets a text, and a provider
half-day with at least 1.5 expected no-shows gets one double-book on its riskiest slot.
""")
code("""
acts = json.loads((ROOT / "reports" / "action_counts.json").read_text())
s = pd.Series(acts["actions"]).sort_values(ascending=False)
print(f"Demo window {acts['demo_window'][0]} to {acts['demo_window'][1]}: {s.sum():,} scheduled appointments across 6 clinics")
(s / s.sum()).round(3).to_frame("share")
""")
md("""
## Takeaways
* The model ranks no-shows well above chance on unseen months, and it beats any single rule such as lead time alone. Calibration is within about 1 point in the first nine deciles. The riskiest decile is overestimated by about 4 points, so the app caps action at one double-book per provider half-day rather than overbooking on every high score.
* Contacting only the high and medium tiers (about 30% of appointments) reaches about half of all no-shows, which fits a 10-minute huddle.
* The strongest levers are operational: past no-shows, long booking lead times and in-person visits. Offering video to high-risk in-person follow-ups targets two of the three at once.
* **Limits:** synthetic data with simulated effects. On real data, retrain, re-check calibration by clinic and payer, and review with clinical and equity stakeholders before use.
""")

nb = nbf.v4.new_notebook(cells=cells, metadata={"kernelspec": {"name": "python3", "display_name": "Python 3", "language": "python"}})
OUT.parent.mkdir(exist_ok=True)
nbf.write(nb, OUT)
print(f"[notebook] wrote {OUT}")
