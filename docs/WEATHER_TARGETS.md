# Humidity, daily extremes and unusually hot days

The statewide forecast now includes experimental daily relative humidity and low/high temperatures for seven dates. The trained hot-day classifier is available for offline evaluation. Its probabilities are withheld on all seven horizons. The forecast page shows the threshold for each date. The existing dashboard formulas continue to supply the separately labelled rule-based values.

## Data and prediction time

The frozen PostgreSQL extract contains 41,777 daily observations across 33 states and union territories, from 1 April 2023 through 10 November 2026. For a forecast starting on D, the input measurements are from D−8 through D−2. The targets are dated D through D+6. A missing input or target excludes that state and origin. The same function constructs features for training and serving.

Each lead has three LightGBM regressors and a binary LightGBM classifier. The regressors predict humidity in percent and daily minimum and maximum temperature in °C. The classifier estimates the chance of a daily high strictly above the 90th percentile of observed training highs for its state and **target month**. This is a local statistical threshold rather than an official heat warning. The predictors include lagged rainfall, humidity and temperatures, three- and seven-day summaries, the seasonal cycle and the state. For physically consistent output, humidity is bounded to 0–100% and crossed low/high estimates meet at their midpoint.

Training used 20,149 complete state-origins through December 2024. January–April 2025 supplied 3,498 separate calibration state-origins for horizon-specific Platt calibration. Validation used 5,610 state-origins in May–October 2025. The historical test used 9,768 state-origins across 296 origin dates. Its first and last eligible target dates were 9 November 2025 and 6 September 2026. Missing observations prevent a complete input-plus-target window later in this partition. Each partition contains its own inputs and targets. Seven leads from the same origin share much of their verifying weather.

## Historical evaluation

Lower values are better. Humidity MAE is in percentage points, temperature MAE in °C, and Brier score is unitless. The dashboard comparison invokes the existing formulas with predictions from the actual temperature v3 pipeline. Its training dates overlap part of the historical benchmark. This measures the behavior of the existing app on recorded weather. It is a retrospective comparison.

| Model or baseline | Validation humidity / low / high MAE | Test humidity / low / high MAE | Validation / test hot-day Brier |
|---|---|---|---|
| Experimental ML | 5.57 / 0.89 / 1.55 | 6.97 / 1.51 / 1.78 | 0.1316 / 0.1621 |
| Current dashboard formulas | 6.21 / 0.97 / 1.68 | 7.27 / 1.32 / 1.74 | — |
| Repeat latest measurement | 6.44 / 1.02 / 1.85 | 7.61 / 1.59 / 1.89 | — |
| Training state/month average or event frequency | 6.87 / 1.08 / 1.78 | 8.19 / 2.19 / 2.36 | 0.0897 / 0.1575 |

| Day | Humidity MAE | Low MAE | High MAE | Hot-day Brier |
|---:|---:|---:|---:|---:|
| 1 | 5.85 | 1.29 | 1.47 | 0.1572 |
| 2 | 6.53 | 1.42 | 1.64 | 0.1613 |
| 3 | 6.90 | 1.49 | 1.74 | 0.1630 |
| 4 | 7.19 | 1.55 | 1.82 | 0.1632 |
| 5 | 7.32 | 1.59 | 1.89 | 0.1631 |
| 6 | 7.48 | 1.62 | 1.93 | 0.1631 |
| 7 | 7.54 | 1.63 | 1.98 | 0.1638 |

Humidity improved on all three baselines in this test. The existing formula had lower overall error for lows and highs. The classifier requires both a better Brier score than the state/month event rate and ten-bin expected calibration error at most 0.08 on validation and test for each horizon. Every lead missed the validation criteria. The pooled calibration error was 0.205 on validation and 0.116 on test. The observed hot-day fraction changed from 10.0% to 18.4%.

The fixed models were also checked on archived point weather for 19–26 November 2026. Across two adjacent origins and 33 states, ML humidity/low/high MAEs were 9.50 / 2.25 / 1.41, versus 10.20 / 1.94 / 1.49 for the dashboard formulas. Hot-day Brier was 0.121 against a seasonal 0.097. This short external replay uses retrospectively retrieved inputs and supplies no operational release evidence.

## Reproduce and inspect

Install the repository's Python requirements. Use the docs/rainfall_v2 benchmark directory from the Weather Targets project ZIP and a new output directory. The web application uses the packaged model without these training observations.

```sh
python backend/train_weather_targets.py --evidence-dir /path/to/extracted-project/docs/rainfall_v2 --output results/weather_targets_rebuild
```

The native LightGBM bundle SHA-256 is `a7da5c5146a626636c85b8d766145e7445348a46adca864521012219b41f9c87`. Independent reruns of the fixed recipe reproduced its bytes. The API checks the checksum, ordered model features, estimator objectives, thresholds, and probability publication evidence on load. `POST /predict` returns `weather_targets_status` and separate daily fields for the ML predictions. A withheld probability or failed forecast has a null value. [Training script](../backend/train_weather_targets.py) · [Bundle](../model/weather_targets_v1.json.gz) · [Full evaluation by lead, artifact and dataset fingerprints](../model/weather_targets_v1_info.json)
