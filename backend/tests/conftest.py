from threading import Event

import pytest


@pytest.fixture(autouse=True)
def startup_weather_check(monkeypatch):
    """Keep unit-test app lifespans from starting a real database/provider job."""
    started = Event()
    monkeypatch.setattr("app.main.catch_up_missed_ingestion", started.set)
    return started
