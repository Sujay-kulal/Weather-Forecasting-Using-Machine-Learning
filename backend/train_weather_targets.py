"""Fit and score the fixed seven-day weather targets on the frozen PostgreSQL extract."""
import argparse
from datetime import date, timedelta
import gzip
import hashlib
import json
from importlib.metadata import version
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.metrics import log_loss

from app.services import feature_service, model_service, rainfall, weather_forecast_service
from app.services import weather_targets as wt
from audit_rainfall_sources import as_frame
from experiment_rainfall import calibrators
from train_rainfall import CONFIG, PERIODS, ROOT

EVIDENCE_DIR = ROOT / "docs/rainfall_v2"
CONFIGURATION = dict(CONFIG, n_estimators=120, num_leaves=18)


def panel(data, states, bounds):
    first, last = map(date.fromisoformat, bounds)
    dates = pd.date_range(first + timedelta(days=7), last - timedelta(days=7)).date
    rows, histories, targets, features = [], [], [], []
    for state, group in data[data.date.between(first, last)].groupby("state"):
        records = {r.date: r for r in group.itertuples(index=False)}
        for origin in dates:
            past = [records.get(origin - timedelta(days=k)) for k in range(1, 8)]
            future = [records.get(origin + timedelta(days=k)) for k in range(1, 8)]
            if None in past or None in future:
                continue
            features.append(wt.features(past, state, origin, states))
            histories.append(past)
            targets.append([[getattr(r, field) for r in future] for field in wt.CONTINUOUS])
            rows.append((state, origin))
    labels = np.asarray(targets)
    return (pd.DataFrame(features, columns=wt.FEATURES), pd.DataFrame(rows, columns=["state", "origin"]),
            {k: labels[:, i, :] for i, k in enumerate(wt.CONTINUOUS)}, histories)


def climatology(training):
    training = training.assign(month=[d.month for d in training.date])
    groups = ["state", "month"]
    thresholds = training.groupby(groups).temp_max.quantile(.90)
    hot = training.temp_max.to_numpy() > thresholds.loc[list(zip(training.state, training.month))].to_numpy()
    table = training.assign(hot_day=hot).groupby(groups)[list(wt.TARGETS)].mean()
    table["threshold"] = thresholds
    return table


def monthly_values(rows, climate):
    columns = {k: [] for k in climate.columns}
    for h in range(1, 8):
        months = (pd.to_datetime(rows.origin) + pd.Timedelta(days=h)).dt.month
        matched = climate.loc[list(zip(rows.state, months))]
        for key in columns:
            columns[key].append(matched[key].to_numpy())
    return {k: np.column_stack(values) for k, values in columns.items()}


def fit(train, calibration, climate):
    x, rows, labels, _ = train
    xc, rc, yc, _ = calibration
    hot_train = labels["temp_max"] > monthly_values(rows, climate)["threshold"]
    hot_cal = yc["temp_max"] > monthly_values(rc, climate)["threshold"]
    models = []
    for i in range(7):
        horizon = {"lead": i+1}
        for key in wt.CONTINUOUS:
            reg = lgb.LGBMRegressor(**CONFIGURATION)
            horizon[key] = reg.fit(x, labels[key][:, i], categorical_feature=["state_code"]).booster_
        clf = lgb.LGBMClassifier(**CONFIGURATION)
        booster = clf.fit(x, hot_train[:, i], categorical_feature=["state_code"]).booster_
        raw = booster.predict(xc, num_threads=1)
        horizon.update(hot_day=booster, calibration=calibrators(raw, hot_cal[:, i])["platt"])
        models.append(horizon)
    return models


def formula_baseline(rows, histories):
    # Evaluate the shipped formulas with their actual dependency, the frozen v3
    # temperature pipeline. Never substitute observed future mean temperatures.
    inputs = pd.concat([feature_service.build_features(past, r.state, r.origin)
                        for r, past in zip(rows.itertuples(), histories)], ignore_index=True)
    means = model_service.pipeline.predict(inputs[model_service.FEATURE_ORDER])
    estimates = []
    for r, past, temps in zip(rows.itertuples(), histories, means):
        days, _ = weather_forecast_service.build_daily_forecasts(past, r.origin + timedelta(days=1), temps)
        estimates.append([[getattr(day, k) for day in days] for k in wt.CONTINUOUS])
    array = np.asarray(estimates)
    return {k: array[:, i, :] for i, k in enumerate(wt.CONTINUOUS)}


def score(actual, predicted, target):
    error = predicted - actual
    if target != "hot_day":
        return dict(mae=float(np.abs(error).mean()), rmse=float(np.sqrt((error**2).mean())))
    bins = np.minimum((10 * predicted).astype(int), 9)
    ece = sum(abs(error[bins == b].sum()) for b in np.unique(bins)) / actual.size
    return dict(brier=float((error**2).mean()), log_loss=float(log_loss(actual.ravel(), predicted.ravel(), labels=[0, 1])),
                ece=float(ece), events=int(actual.sum()), frequency=float(actual.mean()))


def evaluate(part, models, climate):
    x, rows, actual, histories = part
    seasonal = monthly_values(rows, climate)
    actual = dict(actual, hot_day=(actual["temp_max"] > seasonal.pop("threshold")).astype(float))
    persistence = {k: np.repeat([[getattr(past[0], k)] for past in histories], 7, axis=1) for k in wt.CONTINUOUS}
    predictions = dict(ml=wt.infer(models, x), seasonal=seasonal, persistence=persistence,
                       dashboard_formula=formula_baseline(rows, histories))
    report = {}
    for method, values in predictions.items():
        report[method] = {k: dict(overall=score(actual[k], pred, k), by_day=[
            score(actual[k][:, i], pred[:, i], k) for i in range(7)]) for k, pred in values.items()}
    return dict(state_origins=len(rows), distinct_origins=rows.origin.nunique(),
                first_target=str(rows.origin.min()+timedelta(days=1)), last_target=str(rows.origin.max()+timedelta(days=7)),
                scores=report)


def external_replay(states, models, climate, evidence_dir):
    archive = (evidence_dir / "november_archive.json.gz").read_bytes()
    reference = json.loads(gzip.decompress((evidence_dir / "forward_check.json.gz").read_bytes()))
    digest = hashlib.sha256(archive).hexdigest()
    if digest != reference["archive_sha256"]:
        raise ValueError("Weather verification archive checksum mismatch.")
    data = pd.concat([as_frame(batch) for batch in json.loads(gzip.decompress(archive))], ignore_index=True)
    if data.duplicated(["state", "date"]).any():
        raise ValueError("Duplicate external verification state-day.")
    data = data[data.apply(rainfall.valid_observation, axis=1)]
    part = panel(data, states, ("2026-11-11", "2026-11-26"))
    result = evaluate(part, models, climate)
    result.update(source="Open-Meteo best_match point reanalysis, retrieved after issue time",
                  archive_sha256=digest, release_eligible=False)
    return result


def run(output, evidence_dir):
    if output.exists():
        raise FileExistsError("Use a new output directory.")
    ref = json.loads((rainfall.MODEL_DIR / rainfall.METADATA).read_bytes())
    states = ref["states"]
    csv = gzip.decompress((evidence_dir / "observations.csv.gz").read_bytes())
    if hashlib.sha256(csv).hexdigest() != ref["audit"]["snapshot_sha256"]:
        raise ValueError("Unexpected benchmark observations.")
    raw = pd.read_csv(BytesIO(csv), parse_dates=["date"], float_precision="round_trip")
    raw["date"] = raw.date.dt.date
    if raw.duplicated(["state", "date"]).any() or not all(rainfall.valid_observation(r) for r in raw.itertuples()):
        raise ValueError("Invalid or duplicate benchmark observation.")
    climate = climatology(raw[raw.date.between(*map(date.fromisoformat, PERIODS["train"]))])
    training = panel(raw, states, PERIODS["train"])
    calibration = panel(raw, states, PERIODS["calibration"])
    models = fit(training, calibration, climate)
    print("Weights and probability calibration fitted. Scoring frozen configuration.", flush=True)
    evaluation = {k: evaluate(panel(raw, states, PERIODS[k]), models, climate) for k in ("validation", "test")}
    publish = wt.hot_publication(evaluation)
    thresholds = {s: climate.loc[s, "threshold"].loc[list(range(1, 13))].tolist() for s in states}
    bundle = dict(version=wt.VERSION, states=states, features=wt.FEATURES, targets=wt.TARGETS,
                  thresholds=thresholds, publish_hot=publish, models=[
                      dict(m, **{k: m[k].model_to_string() for k in wt.TARGETS}) for m in models])
    content = gzip.compress(json.dumps(bundle, separators=(",", ":"), allow_nan=False).encode(), mtime=0)
    meta = dict(version=wt.VERSION, sha256=hashlib.sha256(content).hexdigest(), periods=PERIODS,
                data_sha256=ref["audit"]["snapshot_sha256"], observations=len(raw), states=states,
                training_state_origins=len(training[0]), calibration_state_origins=len(calibration[0]),
                configuration=CONFIGURATION, packages={p: version(p) for p in ref["packages"]}, features=wt.FEATURES,
                status="research_preview", evaluation_scope="retrospective chronological holdout",
                hot_definition="Target high strictly exceeds the training state/target-month 90th percentile.",
                hot_gate="Brier below state/month event rate and ECE <= 0.08 on both validation and test.",
                publish_hot=publish, evaluation=evaluation, external_replay=external_replay(states, models, climate, evidence_dir),
                formula_temperature_sha256=hashlib.sha256(model_service.MODEL_PATH.read_bytes()).hexdigest())
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as temp:
        stage = Path(temp) / "bundle"
        stage.mkdir()
        (stage / f"{wt.VERSION}.json.gz").write_bytes(content)
        (stage / f"{wt.VERSION}_info.json").write_text(json.dumps(meta, indent=2, allow_nan=False)+"\n", encoding="utf-8")
        wt.read_bundle(stage)
        stage.rename(output)
    print("Hot-day probability publication:", publish)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--evidence-dir", type=Path, default=EVIDENCE_DIR, help="Benchmark directory from the project ZIP")
    args = parser.parse_args()
    run(args.output, args.evidence_dir)
