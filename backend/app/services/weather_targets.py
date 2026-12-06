"""Experimental statewide humidity, daily extremes and unusually hot-day models."""
from datetime import timedelta
from functools import lru_cache
import gzip
import hashlib
import json

import lightgbm as lgb
import numpy as np
import pandas as pd

from app.services import rainfall as rain

VERSION = "weather_targets_v1"
CONTINUOUS = ("humidity", "temp_min", "temp_max")
TARGETS = (*CONTINUOUS, "hot_day")
FEATURES = rain.FEATURES + [
    f"{field}_{stat}" for field in CONTINUOUS for stat in ("latest", "mean3", "mean7")
    if (field, stat) != ("humidity", "latest")
]


def features(history, state, origin, states):
    values = rain.feature_values(history, state, origin, states)
    ordered = sorted(history, key=lambda row: row.date, reverse=True)
    for field in CONTINUOUS:
        series = [getattr(row, field) for row in ordered]
        if field != "humidity":
            values.append(series[0])
        values.extend([sum(series[:3]) / 3, sum(series) / 7])
    return values


def infer(models, frame):
    """Both batch scoring and serving use the same probability and range processing."""
    output = {target: [] for target in TARGETS}
    for horizon in models:
        for target in TARGETS:
            raw = horizon[target].predict(frame, num_threads=1, validate_features=True)
            if not np.isfinite(raw).all():
                raise ValueError("Nonfinite weather model output.")
            if target == "hot_day":
                raw = rain.calibrated_probability(raw, horizon["calibration"])
            output[target].append(raw)
    values = {target: np.column_stack(days) for target, days in output.items()}
    if not all(np.isfinite(v).all() and v.shape == (len(frame), 7) for v in values.values()):
        raise ValueError("Invalid weather model output.")
    values["humidity"] = values["humidity"].clip(0, 100)
    # Project crossed, independently estimated extrema to their common midpoint.
    low, high = values["temp_min"], values["temp_max"]
    middle = (low + high) / 2
    values["temp_min"] = np.minimum(low, middle)
    values["temp_max"] = np.maximum(high, middle)
    return values


def hot_publication(evaluation):
    flags = [True] * 7
    for part in ("validation", "test"):
        scores = evaluation[part]["scores"]
        model, baseline = (scores[k]["hot_day"]["by_day"] for k in ("ml", "seasonal"))
        if len(model) != 7 or len(baseline) != 7:
            raise ValueError("Missing horizon-level hot-day evidence.")
        for i, (m, b) in enumerate(zip(model, baseline)):
            metrics = np.asarray([m["brier"], b["brier"], m["ece"]])
            if not np.isfinite(metrics).all() or ((metrics < 0) | (metrics > 1)).any():
                raise ValueError("Invalid hot-day evaluation metric.")
            flags[i] = flags[i] and m["brier"] < b["brier"] and m["ece"] <= .08
    return flags


def read_bundle(directory):
    meta = json.loads((directory / f"{VERSION}_info.json").read_bytes())
    payload = (directory / f"{VERSION}.json.gz").read_bytes()
    if hashlib.sha256(payload).hexdigest() != meta["sha256"]:
        raise ValueError("Weather model checksum mismatch.")
    doc = json.loads(gzip.decompress(payload))
    if (doc["version"] != VERSION or meta["version"] != VERSION or doc["features"] != FEATURES or doc["targets"] != list(TARGETS)
            or len(doc["models"]) != 7 or len(set(doc["states"])) != len(doc["states"])
            or doc["states"] != meta["states"] or doc["publish_hot"] != hot_publication(meta["evaluation"])
            or set(doc["thresholds"]) != set(doc["states"])
            or len(doc["publish_hot"]) != 7 or any(type(v) is not bool for v in doc["publish_hot"])):
        raise ValueError("Invalid weather model contract.")
    if any(len(series) != 12 or not np.isfinite(series).all() for series in doc["thresholds"].values()):
        raise ValueError("Invalid monthly hot-day thresholds.")
    for lead, horizon in enumerate(doc["models"], 1):
        if (horizon["lead"] != lead or horizon["calibration"].get("method") != "platt"
                or not np.isfinite([horizon["calibration"][k] for k in ("slope", "intercept")]).all()):
            raise ValueError("Invalid weather model horizon or calibration.")
        for target in TARGETS:
            model = lgb.Booster(model_str=horizon[target])
            objective = model.dump_model(num_iteration=1)["objective"].split()[0]
            if model.feature_name() != FEATURES or objective != ("binary" if target == "hot_day" else "regression"):
                raise ValueError("Invalid weather estimator contract.")
            horizon[target] = model
    return doc


@lru_cache(maxsize=1)
def loaded_bundle():
    return read_bundle(rain.MODEL_DIR)


def forecast(history, state, origin, bundle):
    row = features(history, state, origin, bundle["states"])
    values = infer(bundle["models"], pd.DataFrame([row], columns=FEATURES))
    days = []
    for i, publish in enumerate(bundle["publish_hot"]):
        target_date = origin + timedelta(days=i+1)
        days.append(dict(ml_humidity_pct=float(values["humidity"][0, i]),
                         ml_low_c=float(values["temp_min"][0, i]), ml_high_c=float(values["temp_max"][0, i]),
                         ml_hot_day_probability=float(values["hot_day"][0, i]) if publish else None,
                         hot_day_threshold_c=bundle["thresholds"][state][target_date.month - 1]))
    return days
