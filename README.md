# Pocket Huddle: a phone app for the clinic manager's 8am huddle

[![CI](https://github.com/wenchensheng/clinic-pocket-huddle/actions/workflows/ci.yml/badge.svg)](https://github.com/wenchensheng/clinic-pocket-huddle/actions/workflows/ci.yml)

**A mobile-first web app (installable PWA) that tells a primary care clinic manager who is likely to miss today, what to do about it, whether yesterday hit target, and where the last 12 weeks are heading. Built with SQL, Python and scikit-learn on fully synthetic data.**

**[▶ Open the live app](https://wenchensheng.github.io/clinic-pocket-huddle/)** (works best on a phone) · [Model notebook](notebooks/model_evaluation.ipynb) · [Model card](reports/model_card.md) · [KPI SQL](sql/) · Companion project: [Hybrid Clinic KPI Dashboard](https://github.com/wenchensheng/hybrid-clinic-kpi-dashboard)

## Results at a glance

- **No-show model:** ROC AUC **0.686** on a time-based holdout of 24,088 appointments (Jul–Dec 2025); calibration 13.2% predicted vs 12.9% observed, Brier 0.1063
- **Triage value:** contacting only the high + medium risk tiers — about 30% of appointments — reaches **53% of all no-shows**
- **Strongest signals:** each prior no-show multiplies the odds **1.72×**; a video visit cuts them to **0.60×** vs in-person
- **Operational finding:** one clinic (Riverbend) trails its peers on every huddle KPI — no-shows 19.3% vs 10.8–12.9%, utilization 65.5% vs 77–79%

Full detail in [Model results](#model-results-holdout-jul-to-dec-2025-24088-scheduled-appointments) below. All data is synthetic (see the note under the screenshot).

![Pocket Huddle on a phone: Today, Yesterday, Trends and About screens](images/phone_screens.png)

> **All data in this repo is synthetic.** A seeded generator ([`src/generate.py`](src/generate.py)) creates six fictional clinics, 18 fictional providers and 15,000 made-up patients. Patients have only an ID, age band, payer and rural/urban flag: no names, birth dates, record numbers or contact details. Nothing here comes from a real patient, provider or organization.

## Open on your phone

<img src="images/qr_live_app.png" alt="QR code for https://wenchensheng.github.io/clinic-pocket-huddle/" width="160" align="right">

Scan the QR code or go to **https://wenchensheng.github.io/clinic-pocket-huddle/**. Nothing to install and no login.

**Add it to your home screen** so it opens full screen like a native app and works offline:

- **iPhone (Safari):** tap **Share** (the square with an arrow) → **Add to Home Screen** → **Add**.
- **Android (Chrome):** tap **⋮** → **Install app** (or **Add to Home screen**).

It also runs in any desktop browser, shown in a phone-width column.

<br clear="right">

## Business question
Every morning a clinic manager has about ten minutes with the front desk and care team. **Who should we call, which slots should we double-book, which open slots should we fill, and did yesterday hit target?** Today that answer is usually spread across a scheduling report, a KPI dashboard and a spreadsheet on a desktop. This app puts it on one phone screen for a hybrid clinic that runs in-person, video and audio-only visits.

## What the app does

| Screen | What the manager sees |
|---|---|
| **Today** | Booked vs template slots, open slots, virtual share and **expected no-shows** (the sum of predicted risks). Appointments are ranked by no-show risk (high, medium or low), each with a suggested action: *reminder call*, *call to offer a video visit*, *text reminder*, or *double-book this slot*. Tap any row to see why it scored high. Open slots are grouped by provider with a fill suggestion. A *Show what actually happened* switch reveals the real outcome, so you can check the model on any day. |
| **Yesterday** | Five KPI cards against target and against the prior 4-week average, with ▲/▼ indicators colored by whether the change is good: completed visits, no-show rate, video→audio fallback, provider utilization and days to next available. |
| **Trends** | Six touch-friendly charts covering the last 12 full weeks: visits by modality, no-show rate (in-person vs virtual), utilization, days to next available, virtual share and fallback rate. |
| **About** | Business question, data note, methods, model results and links. |

Switch clinics with the chips at the top or by **swiping left and right**. The **demo date** control replays any working day from Oct 1 to Dec 31, 2025, and defaults to the latest. Every view has its own link, for example [Riverbend on Dec 31](https://wenchensheng.github.io/clinic-pocket-huddle/?clinic=C05&date=2025-12-31#today). It supports light and dark mode, uses 44 px+ touch targets and respects the iPhone safe areas.

<p>
<img src="images/phone_today_detail.png" alt="Today screen with a high-risk appointment expanded to show why it scored high" width="260">
<img src="images/phone_yesterday.png" alt="Yesterday KPI cards versus target and 4-week average" width="260">
<img src="images/phone_today_dark.png" alt="Today screen in dark mode" width="260">
</p>

## Data (synthetic)
- **6 clinics** (C01 to C06), the same fictional network as the companion dashboard: Harborside, Maple Grove, Eastbrook, Pine Hollow, **Riverbend (C05)** and Cedar Ridge, across urban, suburban and rural settings.
- **109,588 template slots** (30-minute slots for 18 providers working 4 days a week) and **101,827 appointments** from Jan 2024 to Dec 2025, plus a forward schedule through Mar 2026 so booking lead times are complete at the end of the range.
- **3 modalities:** in-person, video and audio-only. Video visits can fall back to audio.
- Effects are built in on purpose so the analysis has explainable signal: patients with a habit of missing visits, longer booking lead times, in-person visits, Medicaid/self-pay coverage and the 18-44 age band raise no-show risk. Riverbend is the struggling clinic.

## Approach

```
src/generate.py ──► data/raw/*.csv ──► src/db.py ──► SQLite (sql/schema.sql + KPI views)
                                                        │
                    sql/model_features.sql (window functions, no leakage)
                                                        ▼
                    src/model.py  logistic regression, time-based holdout ──► risk_scores table, reports/
                                                        ▼
                    src/actions.py rule-based huddle actions ──► src/export.py ──► docs/data/*.json
                                                        ▼
                    docs/  static PWA (HTML/CSS/vanilla JS + SVG charts, service worker) ──► GitHub Pages
```

1. **SQL does the KPI work.** [`kpi_daily.sql`](sql/kpi_daily.sql) defines every KPI and target in one place. [`kpi_weekly.sql`](sql/kpi_weekly.sql) re-pools weekly sums rather than averaging daily rates. [`open_slots.sql`](sql/open_slots.sql) finds open or cancelled slots for the huddle.
2. **Leak-free features in SQL.** [`model_features.sql`](sql/model_features.sql) counts each patient's no-shows and visits in the prior 365 days with a `RANGE BETWEEN 365 PRECEDING AND 1 PRECEDING` window, so a visit never sees its own outcome. A test recounts this in pandas.
3. **An explainable model.** scikit-learn logistic regression on lead time, prior no-shows, prior visits, modality, age band, payer, visit type, rurality and clinic. The split is **time-based**: train Apr 2024 to Jun 2025 and hold out Jul to Dec 2025. Every demo date in the app falls in the holdout, so the scores on screen are out-of-sample.
4. **Transparent actions** ([`src/actions.py`](src/actions.py)): high risk means a call, offering video when the visit type allows it (chronic follow-up or acute in-person). Medium risk means a text. A provider half-day with at least 1.5 expected no-shows gets **one** double-book on its riskiest slot.
5. **A static, offline app.** The pipeline exports about 1.6 MB of compact JSON. The front end is plain HTML/CSS/JS with hand-rolled SVG charts, so there is no build step and no CDN. A service worker caches everything, so the app opens offline after the first visit.

## Model results (holdout: Jul to Dec 2025, 24,088 scheduled appointments)

| Metric | Result |
|---|---|
| ROC AUC | **0.686** (train 0.694, so no overfitting) |
| Single-feature baselines | lead time only 0.633 · prior no-shows only 0.577 · modality only 0.582 |
| Brier score | **0.1063** vs 0.1125 for always predicting the average |
| Calibration | mean predicted **13.2%** vs observed **12.9%**. Deciles 1-9 are within about 1 point, and the top decile overestimates (34.5% vs 30.3%) |

| Risk tier (cut points from training scores) | Share of appointments | Observed no-show rate | Share of all no-shows |
|---|---|---|---|
| **High** (score ≥ 24.4%) | 10.2% | **30.1%** (2.3× average) | 23.8% |
| **Medium** (≥ 15.0%) | 19.5% | 19.2% | 29.0% |
| **Low** | 70.3% | 8.7% | 47.2% |

**Contacting only the high and medium tiers (about 30% of appointments) reaches 53% of no-shows.** That's a workload a huddle can actually take on.

**What drives the score** (odds ratios; the full table is in the [model card](reports/model_card.md)):

| Factor | Odds ratio |
|---|---|
| Each prior no-show in the last year | **1.72×** |
| Riverbend clinic (vs Harborside) | 1.37× |
| Medicaid (vs commercial) | 1.36× |
| Age 18-44 (vs 45-64) | 1.30× |
| Each extra week of booking lead time | 1.24× |
| Video visit (vs in-person) | **0.60×** |
| Audio-only visit (vs in-person) | **0.44×** |

Ranking holds within every clinic (AUC 0.66-0.69) and payer group (0.64-0.70), as checked in the notebook. Across the 66-day demo window (11,867 scheduled appointments), the rules suggest a text for 19.8%, a call for 9.2% (5.5% reminder calls, 3.7% calls offering video) and a double-book for 0.8%.

<p>
<img src="images/model_roc.png" alt="ROC curve" width="32%">
<img src="images/model_calibration.png" alt="Calibration plot" width="32%">
<img src="images/model_tiers_gains.png" alt="No-show rate by tier and cumulative gains" width="34%">
</p>

**Operational finding:** Riverbend (C05) trails its peers on every huddle KPI in the holdout period. Its no-show rate is 19.3% vs 10.8-12.9% elsewhere, provider utilization is 65.5% vs 77-79%, and days to next available is 25.7 vs 14.8-17.0. That's where outreach and video conversion pay off most.

## How to run

```bash
git clone https://github.com/wenchensheng/clinic-pocket-huddle.git
cd clinic-pocket-huddle
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt

python run_all.py              # generate -> SQLite -> model -> app JSON -> executed notebook (about 15 s)
ruff check src tests scripts run_all.py
pytest -q                      # 8 tests: determinism, de-identification, no leakage, model quality, action rules, app data, PWA paths
python -m http.server -d docs 8000   # then open http://localhost:8000

# optional: phone-sized headless check + screenshots (needs Chromium: `python -m playwright install chromium`)
python scripts/verify_app.py   # or: --chrome /path/to/chrome
```

GitHub Actions runs `ruff` and `pytest` on Python 3.10–3.13 for every push and pull request. The committed notebook was executed with Python 3.13.

`scripts/verify_app.py` serves `docs/` under `/clinic-pocket-huddle/` as GitHub Pages does. It opens the app at **iPhone size (390×844, 3× scale, touch)**, fails on any JavaScript error, taps through every tab, swipes between clinics, checks the manifest, icons, iOS meta tags and service worker, then **reloads with the network off** to prove offline mode works. Results go to `reports/app_verification.json`.

**Deploy:** GitHub Pages → *Deploy from a branch* → `main` / `docs`. All paths are relative, so the app works under the `/clinic-pocket-huddle/` subpath.

## Project structure

```
├── run_all.py                  one-command build
├── src/
│   ├── generate.py             seeded synthetic data (clinics, providers, patients, slots, appointments)
│   ├── db.py                   CSV -> SQLite, runs sql/
│   ├── model.py                logistic regression, time-based holdout, metrics + model card
│   ├── actions.py              huddle action rules (call / offer video / text / double-book, open-slot tips)
│   └── export.py               compact JSON for the app
├── sql/                        schema, KPI views, weekly trends, open slots, leak-free model features
├── notebooks/model_evaluation.ipynb   executed: drivers, ROC, calibration, tiers + gains, odds ratios, fairness by group
├── reports/                    model_card.md, model_metrics.json, action_counts.json, app_verification.json
├── docs/                       the PWA served by GitHub Pages
│   ├── index.html · style.css · app.js
│   ├── manifest.webmanifest · sw.js · icons/ · qr.png
│   └── data/                   meta.json + one JSON file per clinic
├── scripts/                    verify_app.py (phone screenshots + PWA checks), build_notebook.py, make_icons.py, make_qr.py
├── tests/                      pytest suite
└── images/                     phone screenshots, model charts, QR code
```

## Limits and next steps
- The data is synthetic and the effects were planted, so treat the numbers as a demonstration of method, not as findings about real clinics. On real data you would retrain, re-check calibration by clinic and payer, and review with clinical and equity stakeholders.
- Payer and age raise risk scores, so the suggested actions are supportive (reminders, rides, video options) and never remove access.
- Scores are precomputed offline. A production version would refresh nightly from the scheduling system and add a waitlist feed for open-slot filling.

## About
Built by **Chensheng Wen** (healthcare data analyst / BI analyst). M.S. Business Analytics. Companion project: [Hybrid Clinic KPI Dashboard](https://github.com/wenchensheng/hybrid-clinic-kpi-dashboard) ([live](https://wenchensheng.github.io/hybrid-clinic-kpi-dashboard/)).

Licensed under the [MIT License](LICENSE).
