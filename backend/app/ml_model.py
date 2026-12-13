"""Machine-learning model: daily weather features → daily kWh, with uncertainty.

* **Target**: specific yield (kWh per kWp per day), so one model serves any system size.
* **Features**: daily weather aggregates plus the plane-of-array insolation computed by
  pvlib for the configured tilt/azimuth (a physics-informed feature). Day-of-year is
  deliberately *not* a feature: with only 1–2 years of data the model used it to memorise
  when past faults happened (e.g. "September = half output") instead of learning physics.
  Seasonality is still captured through irradiance and temperature.
* **Models**: a ``GradientBoostingRegressor`` (squared error) for the point forecast and
  two ``HistGradientBoostingRegressor`` s with quantile loss (α = 0.1 / 0.9) for an
  80 % prediction interval (the histogram variant is ~10× faster for quantile loss).
* **Evaluation**: time-based split (first 80 % of days train, last 20 % test). After
  evaluation the models are refit on all days for forecasting.
* **User data**: ≥ 90 clean days → full retrain on that data; 14–89 days → the sample
  model is *calibrated* with a single scale factor; fewer days → rejected.
"""

from __future__ import annotations

import datetime as dt
import threading
import uuid
from collections import OrderedDict
from dataclasses import dataclass, field

import numpy as np
import pandas as pd
from sklearn.ensemble import GradientBoostingRegressor, HistGradientBoostingRegressor
from sklearn.inspection import permutation_importance
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score

from .schemas import FeatureImportance, Metrics, ModelInfo, SystemConfig, TestPoint

FEATURE_LABELS: dict[str, str] = {
    "poa_kwh_m2": "Plane-of-array insolation",
    "ghi_kwh_m2": "Global horizontal irradiance",
    "dni_kwh_m2": "Direct normal irradiance",
    "dhi_kwh_m2": "Diffuse irradiance",
    "clearness_index": "Clearness index",
    "diffuse_fraction": "Diffuse fraction",
    "cloud_cover_pct": "Cloud cover",
    "temp_day_mean_c": "Daytime temperature",
    "temp_max_c": "Max temperature",
    "wind_mean_ms": "Wind speed",
    "precipitation_mm": "Precipitation",
}
FEATURES = list(FEATURE_LABELS)

TEST_FRACTION = 0.2
MIN_TRAIN_DAYS = 90
MIN_CALIBRATION_DAYS = 14
OUTAGE_INDEX = 0.6  # days with actual/physics below this are treated as outages/faults
MAX_INDEX = 1.6  # ...and above this as data errors
MAX_REGISTRY = 20

GBR_PARAMS = dict(n_estimators=300, max_depth=3, learning_rate=0.05, subsample=0.8, random_state=42)
QUANTILE_PARAMS = dict(max_iter=200, max_depth=3, learning_rate=0.05, min_samples_leaf=10, random_state=42)


class InsufficientDataError(ValueError):
    """Raised when uploaded history is too short to train or calibrate on."""


def add_features(daily: pd.DataFrame) -> pd.DataFrame:
    """Return the daily frame with every model feature present (hook for derived features)."""
    missing = [f for f in FEATURES if f not in daily.columns]
    if missing:
        raise ValueError(f"Daily data is missing model features: {', '.join(missing)}")
    return daily


def _metrics(y_true: np.ndarray, y_pred: np.ndarray) -> Metrics:
    return Metrics(
        mae=round(float(mean_absolute_error(y_true, y_pred)), 3),
        rmse=round(float(np.sqrt(mean_squared_error(y_true, y_pred))), 3),
        r2=round(float(r2_score(y_true, y_pred)), 3) if len(y_true) > 1 else 0.0,
    )


def _clean_training_rows(frame: pd.DataFrame) -> tuple[pd.DataFrame, int]:
    """Drop days that look like outages or data errors relative to the physics model."""
    frame = frame.dropna(subset=FEATURES + ["actual_kwh", "physics_kwh"])
    index = frame["actual_kwh"] / frame["physics_kwh"].replace(0, np.nan)
    keep = index.between(OUTAGE_INDEX, MAX_INDEX)
    return frame[keep].sort_index(), int((~keep).sum())


@dataclass
class ForecastModel:
    """A trained point + quantile model and its evaluation report."""

    model_id: str
    median: GradientBoostingRegressor
    lower: HistGradientBoostingRegressor
    upper: HistGradientBoostingRegressor
    info: ModelInfo
    calibration_factor: float = 1.0
    created: float = field(default_factory=lambda: dt.datetime.now().timestamp())

    def predict(self, daily: pd.DataFrame, capacity_kwp: float) -> pd.DataFrame:
        """Predict p10/p50/p90 daily kWh for a daily feature frame from :func:`pv_model.daily_summary`."""
        x = add_features(daily)[FEATURES].to_numpy()
        scale = capacity_kwp * self.calibration_factor
        p50 = self.median.predict(x) * scale
        p10 = self.lower.predict(x) * scale
        p90 = self.upper.predict(x) * scale
        stacked = np.sort(np.vstack([p10, p50, p90]), axis=0).clip(min=0)  # no quantile crossing
        return pd.DataFrame({"p10": stacked[0], "p50": stacked[1], "p90": stacked[2]}, index=daily.index)


def _fit_three(
    x: np.ndarray, y: np.ndarray
) -> tuple[GradientBoostingRegressor, HistGradientBoostingRegressor, HistGradientBoostingRegressor]:
    median = GradientBoostingRegressor(loss="squared_error", **GBR_PARAMS).fit(x, y)
    lower = HistGradientBoostingRegressor(loss="quantile", quantile=0.1, **QUANTILE_PARAMS).fit(x, y)
    upper = HistGradientBoostingRegressor(loss="quantile", quantile=0.9, **QUANTILE_PARAMS).fit(x, y)
    return median, lower, upper


def _time_split(frame: pd.DataFrame, test_fraction: float = TEST_FRACTION) -> tuple[pd.DataFrame, pd.DataFrame]:
    n_test = max(1, int(round(len(frame) * test_fraction)))
    return frame.iloc[:-n_test], frame.iloc[-n_test:]


def _test_points(test: pd.DataFrame, predicted: np.ndarray) -> list[TestPoint]:
    return [
        TestPoint(
            date=d,
            actual_kwh=round(float(a), 2),
            predicted_kwh=round(float(p), 2),
            physics_kwh=round(float(ph), 2),
        )
        for d, a, p, ph in zip(test.index, test["actual_kwh"], predicted, test["physics_kwh"])
    ]


def train_model(daily: pd.DataFrame, system: SystemConfig, source: str = "user", model_id: str | None = None) -> ForecastModel:
    """Train a new model on daily data containing ``actual_kwh`` plus physics features.

    Raises:
        InsufficientDataError: if fewer than ``MIN_TRAIN_DAYS`` clean days remain.
    """
    frame, dropped = _clean_training_rows(add_features(daily))
    if len(frame) < MIN_TRAIN_DAYS:
        raise InsufficientDataError(
            f"Need at least {MIN_TRAIN_DAYS} usable days to train a model; got {len(frame)}."
        )
    kwp = system.capacity_kwp
    train, test = _time_split(frame)
    x_train, y_train = train[FEATURES].to_numpy(), train["actual_kwh"].to_numpy() / kwp
    x_test = test[FEATURES].to_numpy()

    median, lower, upper = _fit_three(x_train, y_train)
    pred_test = median.predict(x_test) * kwp
    lo_test, hi_test = lower.predict(x_test) * kwp, upper.predict(x_test) * kwp
    y_test = test["actual_kwh"].to_numpy()
    coverage = float(np.mean((y_test >= np.minimum(lo_test, hi_test)) & (y_test <= np.maximum(lo_test, hi_test))))

    perm = permutation_importance(
        median, x_test, y_test / kwp, n_repeats=5, random_state=0, scoring="r2"
    ).importances_mean
    importance = sorted(
        (
            FeatureImportance(
                feature=f,
                label=FEATURE_LABELS[f],
                importance=round(float(g), 4),
                permutation=round(float(p), 4),
            )
            for f, g, p in zip(FEATURES, median.feature_importances_, perm)
        ),
        key=lambda fi: fi.importance,
        reverse=True,
    )

    info = ModelInfo(
        model_id=model_id or uuid.uuid4().hex[:12],
        source="sample" if source == "sample" else "user",
        mode="trained",
        trained_at=dt.datetime.now(dt.timezone.utc),
        n_train=len(train),
        n_test=len(test),
        train_start=train.index[0],
        train_end=train.index[-1],
        test_start=test.index[0],
        test_end=test.index[-1],
        rows_dropped=dropped,
        ml_metrics=_metrics(y_test, pred_test),
        physics_metrics=_metrics(y_test, test["physics_kwh"].to_numpy()),
        interval_coverage=round(coverage, 3),
        feature_importance=importance,
        test_points=_test_points(test, pred_test),
        notes=[
            f"Time-based split: trained on {train.index[0]} → {train.index[-1]}, "
            f"tested on {test.index[0]} → {test.index[-1]}.",
            f"{dropped} day(s) with output < {OUTAGE_INDEX:.0%} or > {MAX_INDEX:.0%} of the physics "
            "estimate were removed as likely outages / data errors.",
            "After evaluation the model was refit on all clean days for forecasting.",
        ],
    )
    # Refit on everything for deployment.
    median, lower, upper = _fit_three(frame[FEATURES].to_numpy(), frame["actual_kwh"].to_numpy() / kwp)
    return ForecastModel(model_id=info.model_id, median=median, lower=lower, upper=upper, info=info)


def calibrate_model(base: ForecastModel, daily: pd.DataFrame, system: SystemConfig) -> ForecastModel:
    """Scale ``base`` by the median ratio actual / predicted on the user's data.

    The factor is estimated on the first 80 % of days and evaluated on the last 20 %
    (time-based), then re-estimated on all days for forecasting.
    """
    frame, dropped = _clean_training_rows(add_features(daily))
    if len(frame) < MIN_CALIBRATION_DAYS:
        raise InsufficientDataError(
            f"Need at least {MIN_CALIBRATION_DAYS} usable days to calibrate; got {len(frame)}. "
            f"Upload {MIN_TRAIN_DAYS}+ days for a full retrain."
        )
    kwp = system.capacity_kwp
    base_pred = base.median.predict(frame[FEATURES].to_numpy()) * kwp * base.calibration_factor
    frame = frame.assign(base_pred=base_pred)
    train, test = _time_split(frame)

    def factor(part: pd.DataFrame) -> float:
        ratio = part["actual_kwh"] / part["base_pred"].replace(0, np.nan)
        return float(np.clip(ratio.median(), 0.5, 1.5))

    eval_factor = factor(train)
    pred_test = test["base_pred"].to_numpy() * eval_factor
    lo = base.lower.predict(test[FEATURES].to_numpy()) * kwp * base.calibration_factor * eval_factor
    hi = base.upper.predict(test[FEATURES].to_numpy()) * kwp * base.calibration_factor * eval_factor
    y_test = test["actual_kwh"].to_numpy()
    coverage = float(np.mean((y_test >= lo) & (y_test <= hi)))
    final_factor = factor(frame) * base.calibration_factor

    info = base.info.model_copy(
        update=dict(
            model_id=uuid.uuid4().hex[:12],
            source="user",
            mode="calibrated",
            trained_at=dt.datetime.now(dt.timezone.utc),
            n_train=len(train),
            n_test=len(test),
            train_start=train.index[0],
            train_end=train.index[-1],
            test_start=test.index[0],
            test_end=test.index[-1],
            rows_dropped=dropped,
            calibration_factor=round(final_factor, 4),
            ml_metrics=_metrics(y_test, pred_test),
            physics_metrics=_metrics(y_test, test["physics_kwh"].to_numpy()),
            interval_coverage=round(coverage, 3),
            test_points=_test_points(test, pred_test),
            notes=[
                f"Only {len(frame)} usable days uploaded (< {MIN_TRAIN_DAYS}), so the sample model was "
                f"calibrated with a single scale factor ({final_factor:.3f}) instead of retrained.",
                "Feature importances are those of the underlying sample model.",
                "With a short test window R² can be misleading (little variance to explain); prefer MAE/RMSE.",
                f"Factor estimated on {train.index[0]} → {train.index[-1]}, "
                f"evaluated on {test.index[0]} → {test.index[-1]}.",
            ],
        )
    )
    return ForecastModel(
        model_id=info.model_id,
        median=base.median,
        lower=base.lower,
        upper=base.upper,
        info=info,
        calibration_factor=final_factor,
    )


def fit_user_model(base: ForecastModel, daily: pd.DataFrame, system: SystemConfig) -> ForecastModel:
    """Retrain on user data if there is enough of it, otherwise calibrate ``base``."""
    usable, _ = _clean_training_rows(add_features(daily))
    if len(usable) >= MIN_TRAIN_DAYS:
        return train_model(daily, system, source="user")
    return calibrate_model(base, daily, system)


class ModelRegistry:
    """Thread-safe in-memory store of trained models (LRU, the sample model is pinned)."""

    def __init__(self, max_models: int = MAX_REGISTRY) -> None:
        self._models: OrderedDict[str, ForecastModel] = OrderedDict()
        self._lock = threading.Lock()
        self._max = max_models

    def add(self, model: ForecastModel) -> None:
        with self._lock:
            self._models[model.model_id] = model
            self._models.move_to_end(model.model_id)
            while len(self._models) > self._max:
                oldest = next(k for k in self._models if k != "sample")
                del self._models[oldest]

    def get(self, model_id: str) -> ForecastModel | None:
        with self._lock:
            model = self._models.get(model_id)
            if model is not None:
                self._models.move_to_end(model_id)
            return model

    def __len__(self) -> int:
        return len(self._models)
