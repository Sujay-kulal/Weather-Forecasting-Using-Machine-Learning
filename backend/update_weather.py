import sys
import time
import json
import logging
import math
import argparse
import urllib.request
import urllib.error
from datetime import datetime, date, timezone
from email.utils import parsedate_to_datetime
from zoneinfo import ZoneInfo
from typing import Optional
from pathlib import Path

# Make `app` importable
sys.path.insert(0, str(Path(__file__).resolve().parent))

from app.database import SessionLocal
from app.models import WeatherData
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import DBAPIError, SQLAlchemyError

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s: %(message)s")
logger = logging.getLogger("update_weather")

MAX_RATE_LIMIT_WAIT = 120  # seconds, within the hosted ingestion request timeout

STATE_COORDS = {
    'Andhra Pradesh': (15.9129, 79.7400),
    'Arunachal Pradesh': (28.2180, 94.7278),
    'Assam': (26.2006, 92.9376),
    'Bihar': (25.0961, 85.3131),
    'Chandigarh': (30.7333, 76.7794),
    'Chhattisgarh': (21.2787, 81.8661),
    'Dadra And Nagar Haveli And Daman And Diu': (20.3974, 72.8328),
    'Delhi': (28.7041, 77.1025),
    'Goa': (15.2993, 74.1240),
    'Gujarat': (22.2587, 71.1924),
    'Haryana': (29.0588, 76.0856),
    'Himachal Pradesh': (31.1048, 77.1666),
    'Jammu And Kashmir': (33.7782, 76.5762),
    'Jharkhand': (23.6102, 85.2799),
    'Karnataka': (15.3173, 75.7139),
    'Kerala': (10.8505, 76.2711),
    'Madhya Pradesh': (22.9734, 78.6569),
    'Maharashtra': (19.7515, 75.7139),
    'Manipur': (24.6637, 93.9063),
    'Meghalaya': (25.4670, 91.3662),
    'Mizoram': (23.1645, 92.9376),
    'Nagaland': (26.1584, 94.5624),
    'Odisha': (20.9517, 85.0985),
    'Other': (20.5937, 78.9629),
    'Puducherry': (11.9416, 79.8083),
    'Punjab': (31.1471, 75.3412),
    'Rajasthan': (27.0238, 74.2179),
    'Sikkim': (27.5330, 88.5122),
    'Tamil Nadu': (11.1271, 78.6569),
    'Telangana': (18.1124, 79.0193),
    'Tripura': (23.9408, 91.9882),
    'Uttar Pradesh': (26.8467, 80.9462),
    'Uttarakhand': (30.0668, 79.0193),
    'West Bengal': (22.9868, 87.8550)
}

def get_india_today() -> date:
    """Return the current calendar date in India timezone (Asia/Kolkata)."""
    return datetime.now(ZoneInfo("Asia/Kolkata")).date()

def fetch_forecast_for_state(state: str, lat: float, lon: float, days_back: int = 7, max_retries: int = 5):
    """Fetch recent days using the Open-Meteo Forecast API with past_days."""
    url = (
        f"https://api.open-meteo.com/v1/forecast?"
        f"latitude={lat}&longitude={lon}&"
        f"past_days={days_back}&forecast_days=0&"
        f"daily=temperature_2m_max,temperature_2m_min,temperature_2m_mean,precipitation_sum,relative_humidity_2m_mean&"
        f"timezone=Asia%2FKolkata"
    )

    for attempt in range(1, max_retries + 1):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "WeatherUpdate/1.0"})
            with urllib.request.urlopen(req, timeout=20) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                return data
        except Exception as e:
            if isinstance(e, urllib.error.HTTPError) and e.code == 429:
                raise  # The provider quota is shared across all states in this run.
            logger.warning(f"[{state}] Attempt {attempt}/{max_retries} failed: {e}")
            if attempt == max_retries:
                logger.error(f"[{state}] All {max_retries} attempts failed.")
                raise
            time.sleep(2 ** attempt)


def rate_limit_delay(error: urllib.error.HTTPError) -> float:
    """Read Retry-After as seconds or an HTTP date. Use one minute if absent."""
    value = (error.headers.get("Retry-After", "") if error.headers else "").strip()
    if value.isascii() and value.isdecimal():
        return max(1, float(value))
    try:
        until = parsedate_to_datetime(value)
        return max(1, (until - datetime.now(timezone.utc)).total_seconds())
    except (TypeError, ValueError, OverflowError):
        return 60


class IngestionSummary(dict):
    """
    Structured dictionary summary of weather ingestion with backwards-compatible
    numeric evaluation (evaluates equal to records_upserted when compared to int/float).
    """
    def __eq__(self, other):
        if isinstance(other, (int, float)):
            return self.get("records_upserted", 0) == other
        return super().__eq__(other)

    def __ne__(self, other):
        if isinstance(other, (int, float)):
            return self.get("records_upserted", 0) != other
        return super().__ne__(other)

    def __lt__(self, other):
        if isinstance(other, (int, float)):
            return self.get("records_upserted", 0) < other
        return NotImplemented

    def __le__(self, other):
        if isinstance(other, (int, float)):
            return self.get("records_upserted", 0) <= other
        return NotImplemented

    def __gt__(self, other):
        if isinstance(other, (int, float)):
            return self.get("records_upserted", 0) > other
        return NotImplemented

    def __ge__(self, other):
        if isinstance(other, (int, float)):
            return self.get("records_upserted", 0) >= other
        return NotImplemented

    def __int__(self):
        return int(self.get("records_upserted", 0))

    def __float__(self):
        return float(self.get("records_upserted", 0))

    def __index__(self):
        return int(self.get("records_upserted", 0))

    def __format__(self, format_spec):
        if format_spec and format_spec[-1] in "bcdoxXneEfFgG%":
            return format(self.get("records_upserted", 0), format_spec)
        return super().__format__(format_spec)

    def __add__(self, other):
        if isinstance(other, (int, float)):
            return self.get("records_upserted", 0) + other
        return NotImplemented

    def __radd__(self, other):
        if isinstance(other, (int, float)):
            return other + self.get("records_upserted", 0)
        return NotImplemented

    def __sub__(self, other):
        if isinstance(other, (int, float)):
            return self.get("records_upserted", 0) - other
        return NotImplemented

    def __rsub__(self, other):
        if isinstance(other, (int, float)):
            return other - self.get("records_upserted", 0)
        return NotImplemented

    def __mul__(self, other):
        if isinstance(other, (int, float)):
            return self.get("records_upserted", 0) * other
        return NotImplemented

    def __rmul__(self, other):
        if isinstance(other, (int, float)):
            return other * self.get("records_upserted", 0)
        return NotImplemented


WEATHER_FIELDS = {
    "temp_max": "temperature_2m_max",
    "temp_min": "temperature_2m_min",
    "temp_avg": "temperature_2m_mean",
    "rainfall": "precipitation_sum",
    "humidity": "relative_humidity_2m_mean",
}


def parse_completed_days(data: dict, state: str, before: date) -> list[dict]:
    """Read finite complete past days from a provider payload, keyed by date."""
    daily = data.get("daily") if isinstance(data, dict) else None
    if not isinstance(daily, dict) or not isinstance(daily.get("time"), list):
        raise ValueError(f"Malformed API response for state '{state}': missing 'daily' weather payload.")
    series = [daily.get(field, []) for field in WEATHER_FIELDS.values()]
    if not all(isinstance(values, list) for values in series):
        raise ValueError(f"Malformed daily measurements for '{state}'.")

    records = {}
    for label, *measurements in zip(daily["time"], *series):
        day = date.fromisoformat(label)
        if day >= before or any(value is None for value in measurements):
            continue
        values = [float(value) for value in measurements]
        if not all(map(math.isfinite, values)):
            continue
        record = {
            "state": state, "district": "", "location": "", "date": day,
            **dict(zip(WEATHER_FIELDS, values)),
        }
        if day in records and records[day] != record:
            raise ValueError(f"Conflicting provider observations for '{state}' on {day}.")
        records[day] = record
    return list(records.values())


def update_weather(days_back: int = 7, session=None, today: Optional[date] = None) -> IngestionSummary:
    """
    Insert missing completed Open-Meteo days with per-state failure isolation.
    """
    if days_back < 0:
        raise ValueError(f"days_back cannot be negative, got {days_back}")

    close_session = False
    if session is None:
        session = SessionLocal()
        close_session = True

    total_states = len(STATE_COORDS)
    cutoff_today = today or get_india_today()
    logger.info(f"Starting weather update (days_back={days_back}, cutoff_today={cutoff_today}) for {total_states} states...")
    processed_total = 0
    inserted_total = 0
    successful_states = []
    failed_states = []
    failed_state_errors = {}
    waited_for_quota = False
    rate_limited = False

    try:
        for index, (state, coords) in enumerate(STATE_COORDS.items()):
            try:
                if not isinstance(coords, (tuple, list)) or len(coords) != 2:
                    raise ValueError(f"Invalid coordinate configuration for state '{state}': {coords!r}")
                lat, lon = coords
                try:
                    data = fetch_forecast_for_state(state, lat, lon, days_back=days_back)
                except urllib.error.HTTPError as exc:
                    if exc.code != 429 or waited_for_quota:
                        raise
                    delay = rate_limit_delay(exc)
                    if delay > MAX_RATE_LIMIT_WAIT:
                        raise
                    waited_for_quota = True
                    logger.warning("Open-Meteo rate limit reached. Waiting %.0f seconds before retrying.", delay)
                    time.sleep(delay)
                    data = fetch_forecast_for_state(state, lat, lon, days_back=days_back)
                buffer = parse_completed_days(data, state, cutoff_today)
                if not buffer:
                    raise ValueError(f"No complete historical days returned for '{state}'.")

                stmt = pg_insert(WeatherData).values(buffer).on_conflict_do_nothing(
                    constraint="uq_weather_state_dist_loc_date",
                )
                inserted = session.execute(stmt.execution_options(preserve_rowcount=True)).rowcount
                session.commit()
                processed_total += len(buffer)
                inserted_total += inserted
                logger.info("[%s] Inserted %s of %d completed records.", state, inserted, len(buffer))
                successful_states.append(state)

            except Exception as exc:
                if isinstance(exc, DBAPIError) and exc.connection_invalidated:
                    raise RuntimeError("Weather ingestion lost its locked database session.") from None
                try:
                    session.rollback()
                except Exception as rb_exc:
                    if isinstance(rb_exc, DBAPIError) and rb_exc.connection_invalidated:
                        raise RuntimeError("Weather ingestion lost its locked database session.") from None
                    logger.warning("[%s] Session rollback failed (%s).", state, type(rb_exc).__name__)

                message = "Could not write weather data." if isinstance(exc, SQLAlchemyError) else str(exc)
                error_detail = f"{type(exc).__name__}: {message}"
                logger.error(f"[{state}] Ingestion failed: {error_detail}.")
                failed_states.append(state)
                failed_state_errors[state] = error_detail
                if isinstance(exc, urllib.error.HTTPError) and exc.code == 429:
                    rate_limited = True
                    for pending in list(STATE_COORDS)[index + 1:]:
                        failed_states.append(pending)
                        failed_state_errors[pending] = "Deferred because Open-Meteo rate-limited this run."
                    logger.warning("Deferring remaining locations until the next ingestion run.")
                    break

            finally:
                time.sleep(0.5)

        if not failed_states and successful_states:
            status = "success"
        elif not successful_states:
            status = "failed"
        else:
            status = "partial_success"

        summary = IngestionSummary({
            "status": status,
            "total_states": total_states,
            "successful_states": successful_states,
            "failed_states": failed_states,
            "successful_count": len(successful_states),
            "failed_count": len(failed_states),
            # Retain the legacy provider-record counts for API callers.
            "records_upserted": processed_total,
            "records_inserted_or_updated": processed_total,
            "records_inserted": inserted_total,
            "failed_state_errors": failed_state_errors,
            "errors": failed_state_errors,
        })
        if rate_limited:
            summary["reason"] = "provider_rate_limited"
        logger.info(
            f"Weather update completed with status '{status}': "
            f"{len(successful_states)} succeeded, {len(failed_states)} failed, "
            f"{inserted_total} new records from {processed_total} completed records."
        )
        return summary
    finally:
        if close_session:
            session.close()

def main():
    parser = argparse.ArgumentParser(description="Update weather data from Open-Meteo Forecast API.")
    parser.add_argument("--days-back", type=int, default=7, help="Number of past days to fetch (default: 7)")
    args = parser.parse_args()
    from app.services.ingestion_service import run_ingestion_with_lock

    if not 1 <= args.days_back <= 90:
        parser.error("--days-back must be between 1 and 90")
    summary = run_ingestion_with_lock(days_back=args.days_back)
    print(json.dumps(summary, indent=2))
    return 1 if summary["status"] == "failed" else 0

if __name__ == "__main__":
    sys.exit(main())
