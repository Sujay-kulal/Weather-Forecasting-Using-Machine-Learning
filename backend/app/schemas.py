"""
Pydantic schemas - API request/response contracts.

These drive the automatic Swagger documentation at /docs.
"""
from datetime import date as date_type
from datetime import datetime
from typing import List, Literal, Optional

from pydantic import BaseModel, Field, field_validator

from app.services.temperature import normalize_temperature


# ----------------------------- requests -----------------------------
class PredictionRequest(BaseModel):
    preview_rainfall_candidate: bool = Field(False, description="Include research estimates if the rainfall amount model missed its release criterion.")
    state: str = Field(..., min_length=1, max_length=100, description="Indian state name, e.g. 'Karnataka'")
    district: Optional[str] = Field("", max_length=100, description="Reserved for location requests")
    location: Optional[str] = Field("", max_length=100, description="Reserved for location requests")
    forecast_date: date_type = Field(..., description="Day to forecast (YYYY-MM-DD). "
                                                      "Must have 7 days of history before it.")


# ----------------------------- responses -----------------------------
class DayForecast(BaseModel):
    ml_humidity_pct: float | None = Field(None, ge=0, le=100, description="Experimental predicted daily relative humidity (%)")
    ml_low_c: float | None = Field(None, description="Experimental predicted daily minimum temperature (°C)")
    ml_high_c: float | None = Field(None, description="Experimental predicted daily maximum temperature (°C)")
    ml_hot_day_probability: float | None = Field(None, ge=0, le=1, description="Probability of exceeding the state/month high-temperature threshold, when eligible")
    hot_day_threshold_c: float | None = Field(None, description="90th percentile of training-period daily highs for this state and target month (°C)")
    day: int = Field(..., description="Horizon day index 1 to 7")
    date: date_type = Field(..., description="Forecast date (YYYY-MM-DD)")
    temp_avg: float = Field(..., description="Predicted average temperature in deg C")
    temp_min: float = Field(..., description="Rule-based low temperature estimate in deg C")
    temp_max: float = Field(..., description="Rule-based high temperature estimate in deg C")
    feels_like: float = Field(..., description="Apparent / 'feels like' temperature in deg C")
    humidity: float = Field(..., description="Estimated relative humidity in %")
    rainfall: float = Field(..., description="Legacy rule-based precipitation estimate in mm")
    rain_probability: int = Field(..., description="Legacy rule-based chance of rain in percent")
    ml_rainfall_mm: float | None = Field(None, ge=0, description="Expected daily precipitation in mm. Check rainfall_ml_status for research previews.")
    ml_rain_probability: float | None = Field(None, ge=0, le=1, description="Validated calibrated probability of more than 0.1 mm (0–1)")
    condition: str = Field(..., description="Rule-based weather condition")
    condition_icon: str = Field(..., description="Icon identifier, e.g. 'sun', 'cloud-sun', 'rain'")
    comfort: str = Field(..., description="Comfort category, e.g. 'Pleasant & Comfortable'")
    dew_point: float = Field(..., description="Estimated dew point in deg C")
    summary: str = Field(..., description="Rule-based daily outlook using legacy weather estimates")

    @field_validator("temp_avg", "temp_min", "temp_max", "feels_like", "dew_point", mode="before")
    @classmethod
    def normalize_day_temperatures(cls, value):
        return normalize_temperature(value)


class PredictionResponse(BaseModel):
    weather_targets_status: Literal["research_preview", "model_unavailable", "invalid_history", "inference_error"] = "model_unavailable"
    rainfall_ml_status: Literal["available", "research_preview", "amount_withheld", "model_unavailable", "inference_error", "invalid_history"] = "model_unavailable"
    state: str
    district: str = ""
    location: str = ""
    forecast_date: date_type
    predicted_temp_avg: list[float] = Field(..., description="Predicted Temp_Avg for next 7 days in deg C")
    unit: str = "deg C"
    model: str = Field(..., description="Model name that produced the prediction")
    typical_error_mae: Optional[float] = Field(None, description="Test-set MAE of the model")
    last_known: Optional[dict] = Field(None, description="Most recent measurement used")
    daily_forecasts: Optional[List[DayForecast]] = Field(None, description="ML temperature, separately labelled ML rainfall and rule-based weather estimates")
    weather_summary: Optional[str] = Field(None, description="ML temperature average with rule-based highs, lows and precipitation outlook")

    @field_validator("predicted_temp_avg", mode="before")
    @classmethod
    def normalize_predictions(cls, values):
        return [normalize_temperature(value) for value in values]

    @field_validator("last_known", mode="before")
    @classmethod
    def normalize_last_known(cls, value):
        if isinstance(value, dict):
            for k in ("temp_avg", "temp_min", "temp_max"):
                if k in value and value[k] is not None:
                    value[k] = normalize_temperature(value[k])
        return value


class WeatherRecord(BaseModel):
    date: date_type
    state: str
    district: str = ""
    location: str = ""
    temp_max: float
    temp_min: float
    temp_avg: float
    humidity: float
    rainfall: float

    @field_validator("temp_max", "temp_min", "temp_avg", mode="before")
    @classmethod
    def normalize_weather_temperatures(cls, value):
        return normalize_temperature(value)


class WeatherResponse(BaseModel):
    state: str
    district: str = ""
    location: str = ""
    count: int
    records: List[WeatherRecord]


class StatesResponse(BaseModel):
    states: List[str]
    model_states: List[str] = Field(default_factory=list)

class DistrictsResponse(BaseModel):
    districts: List[str]

class LocationsResponse(BaseModel):
    locations: List[str]


class HealthResponse(BaseModel):
    status: str
    database: str
    model_loaded: bool
    last_ingested_at: Optional[datetime] = None


class PredictionRecord(BaseModel):
    id: int
    state: str
    district: str = ""
    location: str = ""
    forecast_date: date_type
    predicted_temp_avg: list[float]
    model_version: Optional[str] = None
    actual_temp: Optional[float] = None
    created_at: datetime

    @field_validator("predicted_temp_avg", mode="before")
    @classmethod
    def normalize_predictions(cls, values):
        return [normalize_temperature(value) for value in values]

    @field_validator("actual_temp", mode="before")
    @classmethod
    def normalize_actual(cls, value):
        return normalize_temperature(value) if value is not None else value


class PredictionsResponse(BaseModel):
    count: int
    predictions: List[PredictionRecord]
    total: int
    limit: int
    offset: int
    stored_count: int
    model_versions: List[str] = Field(default_factory=list)


class LiveModelMetrics(BaseModel):
    model_version: str
    sample_count: int
    model_mae: Optional[float] = None
    persistence_mae: Optional[float] = None
    skill_vs_persistence: Optional[float] = None


class LiveMetricsResponse(BaseModel):
    rolling_days: int
    period_start: date_type
    period_end: date_type
    models: List[LiveModelMetrics]


class ModelInfoResponse(BaseModel):
    model_name: str
    loaded_artifact_version: str
    target: str
    features: List[str]
    metrics: dict
    train_period: List[str]
    test_period: List[str]
    calibration_period: Optional[List[str]] = None
    metrics_status: Optional[str] = None
    validated_for_artifact: Optional[bool] = None
    trained_through: Optional[date_type] = None
    evaluation_note: Optional[str] = None
    interval_status: Optional[str] = None
    evaluation: Optional[dict] = None
    independent_evaluation: Optional[dict] = None


# -------------------- location weather --------------------
class LocationOption(BaseModel):
    """A geocoded India location returned by Open-Meteo or matched from state centres."""
    name: str
    district: str = ""
    state: str = ""
    country: str = "India"
    country_code: str = "IN"
    latitude: float
    longitude: float
    scope: str = "place"  # "state" | "district" | "place"
    geoname_id: Optional[int] = None


class LocationSearchResponse(BaseModel):
    locations: List[LocationOption]


class WeatherDay(BaseModel):
    """One day inside a multi-day ML forecast."""
    date: date_type
    temperature: float

    @field_validator("temperature", mode="before")
    @classmethod
    def normalize_weather_day_temp(cls, value):
        return normalize_temperature(value)


class LocationWeatherRequest(BaseModel):
    location: LocationOption
    forecast_date: date_type


class LocationWeatherResponse(BaseModel):
    location: LocationOption
    forecast_date: date_type
    source: str = Field(
        ...,
        description="Data provenance label, e.g. 'ML Prediction', 'Current Weather', "
                    "'Historical Observations', 'Historical Reanalysis', 'Weather API Forecast'",
    )
    temperature: float
    temperature_min: Optional[float] = None
    temperature_max: Optional[float] = None
    humidity: Optional[float] = None
    rainfall: Optional[float] = None
    wind_speed: Optional[float] = None
    weather_code: Optional[int] = None
    weather_description: Optional[str] = None
    forecast: Optional[List[WeatherDay]] = None
    model: Optional[str] = None
    last_known: Optional[dict] = None
    message: Optional[str] = None

    @field_validator("temperature", "temperature_min", "temperature_max", mode="before")
    @classmethod
    def normalize_location_temps(cls, value):
        return normalize_temperature(value) if value is not None else value


class ProblemDetails(BaseModel):
    """RFC 7807 Problem Details representation."""
    type: str = Field(..., description="A URI reference that identifies the problem type.")
    title: str = Field(..., description="A short, human-readable summary of the problem type.")
    status: int = Field(..., description="The HTTP status code generated by the origin server.")
    detail: str = Field(..., description="A human-readable explanation specific to this occurrence.")
    instance: Optional[str] = Field(None, description="A URI reference identifying the specific occurrence.")


class IngestionResponse(BaseModel):
    """Response schema for administrative weather ingestion triggers."""
    status: str
    reason: Optional[str] = None
    records_upserted: Optional[int] = Field(None, description="Legacy count of completed provider records processed.")
    records_inserted_or_updated: Optional[int] = Field(None, description="Legacy alias for provider records processed.")
    records_inserted: Optional[int] = Field(None, description="Number of missing weather records inserted.")
    total_states: Optional[int] = None
    successful_states: Optional[List[str]] = None
    failed_states: Optional[List[str]] = None
    successful_count: Optional[int] = None
    failed_count: Optional[int] = None
    failed_state_errors: Optional[dict[str, str]] = None
    errors: Optional[dict[str, str]] = None
    actuals_updated: Optional[int] = None
    last_ingested_at: Optional[str] = None
