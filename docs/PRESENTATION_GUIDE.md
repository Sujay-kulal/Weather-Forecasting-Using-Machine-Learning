# Final Presentation & Viva Guide

> **VTU Final-Year B.E. Project (Phase II) — Weather Forecasting Using Machine Learning**  
> Moodlakatte Institute of Technology, Kundapura (MITK) · Visvesvaraya Technological University

---

## 1. Key Facts & Metrics at a Glance

| Metric / Property | Verified Value |
|---|---|
| **Primary Model** | `LightGBM` Multi-Output (`model/weather_model_v3.joblib`, 7 horizon regressors `t+1..t+7`) |
| **Features** | **20 engineered features** (temp/humidity/rainfall lags, rolling 3/7-day stats, cyclical month/DOY sin/cos, Season, State) |
| **Geographical Scope** | **33 model-supported Indian states & union territories** |
| **Training Data Cutoff** | `2026-10-22` (Open-Meteo reanalysis + PSP historical weather archive) |
| **Independent Evaluation Window** | **30 out-of-sample origins** (`2026-10-31` to `2026-11-29`), targets `2026-11-01` to `2026-12-06` (**8-day embargo enforced**, **990 state-origin samples**, **6,930 predictions**) |
| **Independent LightGBM Performance** | **MAE = 1.0412 °C** · **RMSE = 1.4232 °C** · **R² = 0.9721** |
| **Improvement Over Baselines** | **+17.5% MAE skill vs Persistence** (`1.2623 °C`), **+42.9% MAE skill vs Climatology** (`1.8246 °C`) |
| **Day 1 -> Day 7 MAE Growth** | Day 1: `0.85 °C` (`R² 0.980`) → Day 4: `1.06 °C` → Day 7: `1.16 °C` (`R² 0.968`) |
| **Secondary Models** | Rainfall v1 (`model/rainfall_v1.json.gz`): calibrated binary probabilities days 1–6 (amounts behind opt-in preview) · Experimental weather targets (`weather_targets_v1.json.gz`): humidity, low/high & threshold preview |
| **Live Production Backend** | FastAPI + PostgreSQL (Neon serverless) + Render (`https://weather-forecasting-using-machine.onrender.com/docs`) |
| **Test Verification** | **240 backend unit tests** + **11 PostgreSQL integration tests** + **66 frontend component/regression tests** + **81 AST-preserved baseline functions** |

---

## 2. Live 5-Minute Presentation Flow

1. **Pre-Flight (15 minutes before presentation)**
   - Wake the backend: open `https://weather-forecasting-using-machine.onrender.com/ready` (waits ~20–30s if sleeping on free tier).
   - If demoing locally with Vite or Docker:
     ```sh
     cd frontend
     set WEATHER_API_PROXY_TARGET=https://weather-forecasting-using-machine.onrender.com
     npm run dev
     ```
     and open `http://127.0.0.1:5173`.
   - Confirm top-right status pill shows **System Live**.

2. **Tab 1 — Weather Forecast (~1 min)**
   - Select **Karnataka** -> keep the latest available date (`2026-12-27` / latest `+2` days) -> click **Generate 7-Day Forecast**.
   - Highlight: Hero ML average temperature, **Day 1–Day 7 interactive horizon cards**, rule-based vs ML rainfall probability badge distinction (academic honesty), experimental humidity/min/max table, and continuity chart connecting stored PostgreSQL observations with predicted values.

3. **Tab 2 — India Weather Map (~1 min)**
   - Show interactive choropleth colored by Day 1 LightGBM temperature forecasts across all 33 states/UTs + live Open-Meteo city telemetry markers.
   - Switch Horizon **D1 → D3** (or Overlay **Temperature → Relative Humidity**) and select a state or search a city (e.g., **Bengaluru** / **Pune**) to show live state telemetry & cross-tab handoff (`Open Full Forecast Details →`).

4. **Tab 3 — ML Project Overview (~45 sec)**
   - Walk through the 5-stage end-to-end architecture diagram (`Raw Data (PostgreSQL)` → `Feature Pipeline (20 features)` → `LightGBM Multi-Output` → `FastAPI Inference` → `React 18 UI`), the 20-feature taxonomy, and the 5 anti-leakage safeguards.

5. **Tab 4 — Weather History (~30 sec)**
   - Select **Karnataka** -> show PostgreSQL time-series chart (`Temperature`, `Rainfall & Humidity`, `Combined View`), date preset (`Past 30 Days`), and sortable paginated table.

6. **Tab 5 — Model Performance (~1 min)**
   - Point out the **Independent Post-Cutoff Evaluation (`2026-10-31 → 2026-11-29`, 6,930 predictions)** vs **Training-Overlap Diagnostic**, Day 1–7 error progression curve, and **MAE / RMSE / R²** comparison against Persistence and Climatology.

7. **Tab 6 — Prediction History (~30 sec)**
   - Click any prediction row -> inspect the modal comparing 7-day forecast values against Day 1 baseline delta and observed actuals when available.

---

## 3. Expected VTU Panel Questions & Direct Answers

1. **Why did you use LightGBM multi-output regression instead of LSTM or deep learning?**
   - On tabular daily state-level weather panels (`~140k` rows), gradient boosted trees (`LightGBM`) converge in seconds, handle categorical `State`/`Season` features directly with `StandardScaler` + `OneHotEncoder`, avoid overfitting, and run CPU inference without GPU hardware while achieving `1.04 °C` MAE and `0.9721 R²` across 7 horizons.

2. **How do you guarantee there is zero data leakage in training and inference?**
   - Three layers: (1) SQL queries filter strictly `WeatherData.date < asof` (`D - 1`) and `WeatherData.date < today`; (2) `build_features()` enforces 7 consecutive calendar days (`D-2..D-8`) with no missing gaps or forward fill; (3) evaluation enforces an **8-day embargo** after training cutoff `2026-10-22` (`first_eligible_origin = 2026-10-31`) because horizon `H=7` predicts through `T_cutoff + 7`.

3. **Why is Persistence baseline lagged by D-2 instead of D-1?**
   - Forecasting for date `D` runs before day `D-1` completes in operational India timezone (`date < asof` where `asof = D-1`), so the latest guaranteed complete measurement is `D-2`. Comparing LightGBM against `D-2` persistence gives a strictly fair operational benchmark (`+17.5%` MAE improvement).

4. **Why are rainfall amounts behind a "research preview" checkbox instead of enabled by default?**
   - Pre-registered release governance required beating persistence/climatology RMSE by at least `1%` independently. `rainfall_v1` achieved `+0.85%` (`+0.083 mm`) on continuous amounts, so by policy amounts stay opt-in behind `preview_rainfall_candidate`, while calibrated rain occurrence probability (`>0.1 mm`) passed validation for Days 1–6 and is shown by default.

5. **Why does the system reject district or station-level ML predictions (`HTTP 422`)?**
   - `weather_model_v3.joblib` was trained exclusively on statewide representative coordinates across the 33 regions (`WeatherData.district == ""`). Rather than fabricating statewide forecasts as local city forecasts, `POST /predict` explicitly validates `district == ""` and `location == ""`, while still allowing city-level historical browsing and Open-Meteo current observations on the map.

6. **How do you prevent race conditions during automated daily Open-Meteo ingestion?**
   - `run_ingestion_with_lock()` uses PostgreSQL session advisory locks (`pg_try_advisory_lock`) on a direct non-pooled PostgreSQL connection (deriving Neon's direct hostname from `-pooler.` URLs when needed), commits before provider HTTP I/O, isolates failures per state, performs idempotent `ON CONFLICT` upserts, invalidates `prediction_cache`, and backfills `actual_temp` on past predictions.

7. **How are model artifacts verified against tampering or schema drift?**
   - On startup, `model_service.py` checks `weather_model_v3.joblib`'s SHA-256 against `model_info.json`, validates all 20 feature names/order (`FEATURE_ORDER`), verifies all 33 encoded state categories and 7 regressors, and raises immediately on mismatch. `test_consistency.py` asserts training vs serving feature parity within `1e-9`.
