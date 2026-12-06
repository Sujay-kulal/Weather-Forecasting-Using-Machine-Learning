from datetime import date, timedelta
import gzip
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from app.services import rainfall
from app.services import weather_targets as wt
from train_weather_targets import climatology, monthly_values, panel


def observed():
    fixture = Path(__file__).parent / "fixtures/rainfall_karnataka.csv"
    data = pd.read_csv(fixture, parse_dates=["date"])
    data["date"] = data.date.dt.date
    return data


def test_dates_labels_and_serving_features_match():
    data = observed()
    states = ["Karnataka"]
    bounds = tuple(str(d) for d in (data.date.min(), data.date.max()))
    x, rows, targets, histories = panel(data, states, bounds)
    mid = len(x) // 2
    origin = rows.origin.iloc[mid]
    assert [r.date for r in histories[mid]] == [origin-timedelta(days=i) for i in range(1, 8)]
    assert list(x.iloc[mid]) == wt.features(histories[mid][::-1], "Karnataka", origin, states)
    dates = [origin+timedelta(days=i) for i in range(1, 8)]
    for k in wt.CONTINUOUS:
        np.testing.assert_allclose(targets[k][mid], data.set_index("date").loc[dates, k])
    missing = data[data.date != origin-timedelta(days=1)]
    assert origin not in panel(missing, states, bounds)[1].origin.tolist()


def test_hot_threshold_uses_target_month_and_strict_exceedance():
    data = observed()
    climate = climatology(data)
    rows = pd.DataFrame({"state": ["Karnataka"], "origin": [date(2026, 8, 30)]})
    values = monthly_values(rows, climate)
    for i in range(7):
        month = (rows.origin[0]+timedelta(days=i+1)).month
        highs = data.loc[[d.month == month for d in data.date], "temp_max"]
        q = highs.quantile(.90)
        assert values["threshold"][0, i] == pytest.approx(q)
        assert values["hot_day"][0, i] == pytest.approx((highs > q).mean())


def test_bundle_integrity_and_publication(tmp_path):
    bundle = wt.loaded_bundle()
    data = observed()
    origin = date(2026, 8, 30)
    past = list(data[data.date.between(origin-timedelta(days=7), origin-timedelta(days=1))].itertuples())
    days = wt.forecast(past, "Karnataka", origin, bundle)
    assert len(days) == 7
    for lead, day in enumerate(days):
        assert day["ml_low_c"] <= day["ml_high_c"]
        assert 0 <= day["ml_humidity_pct"] <= 100
        assert (day["ml_hot_day_probability"] is not None) == bundle["publish_hot"][lead]
        month = (origin+timedelta(days=lead+1)).month
        assert day["hot_day_threshold_c"] == bundle["thresholds"]["Karnataka"][month-1]
    with pytest.raises(rainfall.InvalidRainfallHistory):
        wt.forecast(past[:-1], "Karnataka", origin, bundle)
    name = f"{wt.VERSION}_info.json"
    (tmp_path / name).write_bytes((rainfall.MODEL_DIR / name).read_bytes())
    (tmp_path / f"{wt.VERSION}.json.gz").write_bytes(gzip.compress(b"{}"))
    with pytest.raises(ValueError, match="checksum"):
        wt.read_bundle(tmp_path)
    evidence = json.loads((tmp_path / name).read_bytes())["evaluation"]
    for split in evidence.values():
        split["scores"]["ml"]["hot_day"]["by_day"][0].update(brier=.01, ece=.02)
        split["scores"]["seasonal"]["hot_day"]["by_day"][0]["brier"] = .10
    assert wt.hot_publication(evidence)[0]
    evidence["test"]["scores"]["ml"]["hot_day"]["by_day"][0]["ece"] = .09
    assert not wt.hot_publication(evidence)[0]
