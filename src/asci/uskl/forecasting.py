"""
Empirical PortWatch Statistical Forecasting, Recovery Fitting, and Monte Carlo
CVaR Scenario Sampling (Workstream 4).

Replaces flat baselines and fixed 3-point scenario guesses with:
  1. Additive Weekly-Seasonal Holt-Winters + Split-Conformal 90% Prediction Intervals
     (with EWMA conformal fallback on shorter 4-13 day series).
  2. Empirical PortWatch Drop-and-Recovery Curve Extraction from historical observations.
  3. Stratified Monte Carlo / Empirical Bootstrap Scenario Generation for Stage D CVaR.
"""

from __future__ import annotations

import math
import random
from datetime import datetime, timedelta
from statistics import NormalDist
from typing import TYPE_CHECKING

import numpy as np
from pydantic import BaseModel, ConfigDict, Field

from asci.core.state import DisruptionEvent, Scenario

if TYPE_CHECKING:
    from asci.uskl.timeseries_store import PortObservation


class ForecastPoint(BaseModel):
    """Single future day vessel-call point forecast with 90% split-conformal bounds."""

    model_config = ConfigDict(frozen=True)

    date: str
    predicted_calls: float = Field(ge=0.0)
    lower_90: float = Field(ge=0.0)
    upper_90: float = Field(ge=0.0)


class PortForecastResult(BaseModel):
    """Port-level statistical forecast and conformal residual diagnostics."""

    model_config = ConfigDict(frozen=True)

    entity_id: str
    method: str
    observation_count: int = Field(ge=0)
    seasonal_period: int = Field(ge=1)
    residual_std: float = Field(ge=0.0)
    conformal_q90: float = Field(ge=0.0)
    points: list[ForecastPoint] = Field(default_factory=list)
    # Number of out-of-sample one-step residuals behind the interval, and whether the split-conformal
    # 90% guarantee applies (needs >= 9 residuals the model was not tuned on; holds for horizon 1).
    calibration_size: int = Field(default=0, ge=0)
    coverage_guaranteed: bool = False


def _fit_additive_holt_winters(
    y: np.ndarray,
    alpha_l: float,
    beta_t: float,
    gamma_s: float,
    period: int = 7,
) -> tuple[float, float, list[float], np.ndarray]:
    """Run one-step-ahead additive Holt-Winters over `y` and return `(level, trend, season, fitted)`."""
    n = len(y)
    init_mean = float(np.mean(y[:period]))
    season = [float(y[i]) - init_mean for i in range(period)]
    level = init_mean
    trend = float((np.mean(y[period : 2 * period]) - init_mean) / period) if n >= 2 * period else 0.0
    fitted = np.zeros(n, dtype=float)
    fitted[:period] = init_mean + np.array(season)

    for t in range(period, n):
        s_idx = t % period
        pred = level + trend + season[s_idx]
        fitted[t] = max(0.0, pred)
        prev_level = level
        level = alpha_l * (float(y[t]) - season[s_idx]) + (1.0 - alpha_l) * (level + trend)
        trend = beta_t * (level - prev_level) + (1.0 - beta_t) * trend
        season[s_idx] = gamma_s * (float(y[t]) - level) + (1.0 - gamma_s) * season[s_idx]

    return level, trend, season, fitted


def forecast_port_calls(
    entity_id: str,
    observations: list[PortObservation],
    horizon_days: int = 7,
    alpha: float = 0.10,
) -> PortForecastResult:
    """
    Forecast future daily vessel calls with split-conformal 90% prediction bands.
    Uses Additive Weekly-Seasonal Holt-Winters when >= 14 days exist, else EWMA conformal.
    """
    n = len(observations)
    if n < 4:
        return PortForecastResult(
            entity_id=entity_id,
            method="insufficient_data",
            observation_count=n,
            seasonal_period=1,
            residual_std=0.0,
            conformal_q90=0.0,
            points=[],
        )

    y = np.array([float(o.vessel_calls) for o in observations], dtype=float)
    try:
        last_dt = datetime.strptime(str(observations[-1].obs_date)[:10], "%Y-%m-%d")
    except ValueError:
        last_dt = datetime(2026, 1, 1)

    min_cal = math.ceil(1.0 / alpha) - 1  # 9 residuals for a 90% split-conformal quantile
    if n >= 14:
        period = 7
        # Split: tune smoothing parameters on the head only; the tail is a calibration set the model
        # never saw while being tuned. Too short for both -> tune on everything, report a plain
        # residual interval (no coverage guarantee).
        cal_n = max(min_cal, n // 3)
        split = n - cal_n >= 2 * period
        tune_end = n - cal_n if split else n
        best_rmse = float("inf")
        best_cfg = (0.30, 0.0, 0.10)
        for a_l in (0.15, 0.30, 0.50):
            for b_t in (0.0, 0.10):
                for g_s in (0.10, 0.25):
                    _, _, _, fit_head = _fit_additive_holt_winters(y[:tune_end], a_l, b_t, g_s, period=period)
                    rmse = float(np.sqrt(np.mean((y[period:tune_end] - fit_head[period:]) ** 2)))
                    if rmse < best_rmse:
                        best_rmse = rmse
                        best_cfg = (a_l, b_t, g_s)
        # Run the filter over the full series with the chosen parameters: fit[t] is a one-step-ahead
        # forecast made before y[t] was seen, so tail residuals are honest out-of-sample errors.
        lvl, trd, seas, fit = _fit_additive_holt_winters(y, *best_cfg, period=period)
        abs_res = np.abs(y[tune_end:] - fit[tune_end:]) if split else np.abs(y[period:] - fit[period:])
        raw_preds = [max(0.0, lvl + h * trd + seas[(n + h - 1) % period]) for h in range(1, horizon_days + 1)]
        guaranteed = split and len(abs_res) >= min_cal
        method = "seasonal_holt_winters_conformal" if guaranteed else "seasonal_holt_winters_residual_interval"
    else:
        period = 1
        alpha_ewma = 0.35
        lvl = float(y[0])
        fit = np.zeros(n, dtype=float)
        fit[0] = lvl
        for t in range(1, n):
            fit[t] = max(0.0, lvl)
            lvl = alpha_ewma * float(y[t]) + (1.0 - alpha_ewma) * lvl
        # The EWMA constant is fixed (never fitted), so every one-step residual is out-of-sample.
        abs_res = np.abs(y[1:] - fit[1:])
        raw_preds = [max(0.0, lvl) for _ in range(1, horizon_days + 1)]
        guaranteed = len(abs_res) >= min_cal
        method = "ewma_conformal" if guaranteed else "ewma_residual_interval"

    m = len(abs_res)
    if m > 0:
        sorted_res = np.sort(abs_res)
        k_idx = min(m - 1, max(0, math.ceil((1.0 - alpha) * (m + 1)) - 1))
        q90 = float(sorted_res[k_idx])
        res_std = float(np.std(abs_res))
    else:
        q90 = 0.0
        res_std = 0.0

    points: list[ForecastPoint] = []
    for h, pred in enumerate(raw_preds, start=1):
        # Guarantee is for one step ahead; widening by sqrt(h) is a random-walk heuristic for h > 1.
        hw = q90 * math.sqrt(h)
        points.append(
            ForecastPoint(
                date=(last_dt + timedelta(days=h)).strftime("%Y-%m-%d"),
                predicted_calls=round(pred, 2),
                lower_90=round(max(0.0, pred - hw), 2),
                upper_90=round(pred + hw, 2),
            )
        )

    return PortForecastResult(
        entity_id=entity_id,
        method=method,
        observation_count=n,
        seasonal_period=period,
        residual_std=round(res_std, 4),
        conformal_q90=round(q90, 4),
        points=points,
        calibration_size=m,
        coverage_guaranteed=guaranteed,
    )


def fit_empirical_recovery_curve(
    observations: list[PortObservation],
    drop_threshold_ratio: float = 0.70,
    max_days: int = 7,
) -> tuple[list[float], list[list[float]]]:
    """
    Detect historical arrival drop episodes (`y[i] < drop_threshold_ratio * rolling_baseline`)
    and extract normalized `[0.05, 1.0]` multi-day recovery trajectories.
    """
    n = len(observations)
    if n < 10:
        return [], []

    y = [float(o.vessel_calls) for o in observations]
    episodes: list[list[float]] = []
    cooldown_until = -1

    for i in range(7, n):
        if i < cooldown_until:
            continue
        prior = y[max(0, i - 21) : i]
        base = sum(prior) / len(prior)
        if base <= 0.5:
            continue
        if y[i] < drop_threshold_ratio * base:
            ep = [
                round(min(1.0, max(0.05, y[i + d] / base)), 4)
                for d in range(min(max_days, n - i))
            ]
            if ep:
                episodes.append(ep)
                cooldown_until = i + 5

    if not episodes:
        return [], []

    max_len = max(len(ep) for ep in episodes)
    mean_curve: list[float] = []
    for d in range(max_len):
        vals = [ep[d] for ep in episodes if d < len(ep)]
        mean_curve.append(round(sum(vals) / len(vals), 4))
    return mean_curve, episodes


def sample_monte_carlo_scenarios(
    *,
    event: DisruptionEvent,
    expected_mult: float,
    ts_curve: list[float],
    empirical_episodes: list[list[float]],
    residual_cv: float,
    evidence_conf: float,
    n_scenarios: int,
    rng: random.Random,
) -> list[Scenario]:
    """
    Generate stratified Monte Carlo & empirical-bootstrap recovery scenarios for CVaR LP optimization.
    Deterministic for a fixed `(event, ts_curve, empirical_episodes, rng.seed)`.
    """
    n = max(3, min(50, n_scenarios))
    sigma = max(0.08, min(0.32, 0.10 + 0.35 * max(0.0, residual_cv) + 0.15 * (1.0 - evidence_conf)))
    window = max(1, min(len(ts_curve) if ts_curve else 5, math.ceil(event.estimated_duration_days)))

    # Stratified sampling of the standard-normal shock z. The lower tail gets extra draws so CVaR sees
    # severe shocks, and every draw is weighted by (stratum mass / draws in stratum), so expected cost
    # stays unbiased. (Previously tail draws were forced but weighted 1/n, over-weighting bad outcomes.)
    tail_mass = 0.10
    lower_n = max(2, n // 5)
    upper_n = 1 if n >= 5 else 0
    mid_n = n - lower_n - upper_n
    strata = [
        (0.0, tail_mass, lower_n),
        (tail_mass, 1.0 - tail_mass if upper_n else 1.0, mid_n),
        *([(1.0 - tail_mass, 1.0, upper_n)] if upper_n else []),
    ]
    std_normal = NormalDist()

    samples: list[tuple[float, float, float]] = []
    for lo, hi, count in strata:
        if count <= 0:
            continue
        weight = (hi - lo) / count
        for _ in range(count):
            if empirical_episodes:
                ep = empirical_episodes[rng.randrange(len(empirical_episodes))]
                ep_w = min(len(ep), window)
                ep_mean = sum(ep[:ep_w]) / ep_w
                base_draw = 0.5 * ep_mean + 0.5 * expected_mult
            else:
                base_draw = expected_mult
            u = lo + (hi - lo) * rng.random()
            z = std_normal.inv_cdf(min(1.0 - 1e-9, max(1e-9, u)))
            mult = round(max(0.05, min(0.95, base_draw + z * sigma)), 4)
            dur_jitter = math.exp(rng.gauss(0.0, 0.18))
            dur = round(max(0.5, min(14.0, event.estimated_duration_days * dur_jitter)), 2)
            samples.append((mult, dur, weight))

    # Order from lowest multiplier (worst severity) to highest; renormalise rounded weights to sum to 1.
    samples.sort(key=lambda t: (t[0], -t[1]))
    probs = [round(w, 6) for _, _, w in samples]
    largest = max(range(len(probs)), key=lambda i: probs[i])
    probs[largest] = round(max(1e-6, 1.0 - (sum(probs) - probs[largest])), 6)
    samples_md = [(m, d) for m, d, _ in samples]

    scenarios: list[Scenario] = []
    for idx, ((mult, dur), prob) in enumerate(zip(samples_md, probs, strict=True), start=1):
        scenarios.append(
            Scenario(
                scenario_id=f"SCENARIO_MC_{idx:02d}",
                name=f"MC Draw #{idx:02d} (cap={round(mult * 100)}%, {dur}d)",
                probability=prob,
                capacity_multipliers={event.primary_entity_id: mult},
                duration_days=dur,
            )
        )
    return scenarios


def detect_recovery_episodes(
    observations: list[PortObservation],
    drop_ratio: float = 0.60,
    baseline_days: int = 28,
    smooth_days: int = 7,
    horizon_days: int = 14,
    cooldown_days: int = 28,
    min_baseline_calls: float = 2.0,
) -> list[dict[str, object]]:
    """
    Find sustained port-call drops in a long daily history and return each recovery trajectory.

    Daily call counts are small (often 1-10), so single-day dips are mostly noise. A drop is flagged
    when the trailing `smooth_days` mean falls below `drop_ratio` x the mean of the preceding
    `baseline_days`; its trajectory is the smoothed series over the next `horizon_days`, normalised to
    that baseline. Validated on IMF PortWatch: it recovers Cyclone Michaung (Chennai and Kamarajar,
    2023-12-05), Cyclone Biparjoy (Mundra, 2023-06-14) and the 2020 COVID lockdown (JNPA).
    Ports whose baseline is below `min_baseline_calls` are too sparse to measure and yield nothing.
    """
    y = [float(o.vessel_calls) for o in observations]
    dates = [str(o.obs_date) for o in observations]
    n = len(y)
    if n < baseline_days + smooth_days + horizon_days:
        return []
    rolling = [0.0] * n
    window_sum = 0.0
    for i in range(n):
        window_sum += y[i]
        if i >= smooth_days:
            window_sum -= y[i - smooth_days]
        rolling[i] = window_sum / min(i + 1, smooth_days)

    episodes: list[dict[str, object]] = []
    i = baseline_days + smooth_days
    while i < n - horizon_days:
        base_slice = y[i - smooth_days - baseline_days + 1 : i - smooth_days + 1]
        base = sum(base_slice) / len(base_slice)
        if base >= min_baseline_calls and rolling[i] < drop_ratio * base:
            curve = [round(min(1.0, max(0.05, rolling[i + k] / base)), 4) for k in range(horizon_days)]
            episodes.append({"start_date": dates[i], "baseline_calls": round(base, 3), "curve": curve})
            i += cooldown_days
            continue
        i += 1
    return episodes
