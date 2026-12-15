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

    if n >= 14:
        period = 7
        best_rmse = float("inf")
        best_params = (0.0, 0.0, [0.0] * period, np.zeros(n))
        for a_l in (0.15, 0.30, 0.50):
            for b_t in (0.0, 0.10):
                for g_s in (0.10, 0.25):
                    lvl, trd, seas, fit = _fit_additive_holt_winters(y, a_l, b_t, g_s, period=period)
                    rmse = float(np.sqrt(np.mean((y[period:] - fit[period:]) ** 2)))
                    if rmse < best_rmse:
                        best_rmse = rmse
                        best_params = (lvl, trd, seas, fit)
        lvl, trd, seas, fit = best_params
        abs_res = np.abs(y[period:] - fit[period:])
        raw_preds = [max(0.0, lvl + h * trd + seas[(n + h - 1) % period]) for h in range(1, horizon_days + 1)]
        method = "seasonal_holt_winters_conformal"
    else:
        period = 1
        alpha_ewma = 0.35
        lvl = float(y[0])
        fit = np.zeros(n, dtype=float)
        fit[0] = lvl
        for t in range(1, n):
            fit[t] = max(0.0, lvl)
            lvl = alpha_ewma * float(y[t]) + (1.0 - alpha_ewma) * lvl
        abs_res = np.abs(y[1:] - fit[1:])
        raw_preds = [max(0.0, lvl) for _ in range(1, horizon_days + 1)]
        method = "ewma_conformal"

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

    samples: list[tuple[float, float]] = []
    # Guarantee stratified lower-tail coverage so CVaR (alpha=0.90) sees realistic extreme severity shocks
    tail_count = max(2, n // 5)
    for i in range(n):
        if empirical_episodes:
            ep = empirical_episodes[rng.randrange(len(empirical_episodes))]
            ep_w = min(len(ep), window)
            ep_mean = sum(ep[:ep_w]) / ep_w
            base_draw = 0.5 * ep_mean + 0.5 * expected_mult
        else:
            base_draw = expected_mult

        if i < tail_count:
            z = -abs(rng.gauss(1.35, 0.45))
        elif i == tail_count and n >= 5:
            z = abs(rng.gauss(1.10, 0.35))
        else:
            z = rng.gauss(0.0, 1.0)

        mult = round(max(0.05, min(0.95, base_draw + z * sigma)), 4)
        dur_jitter = math.exp(rng.gauss(0.0, 0.18))
        dur = round(max(0.5, min(14.0, event.estimated_duration_days * dur_jitter)), 2)
        samples.append((mult, dur))

    # Order from lowest multiplier (worst severity) to highest
    samples.sort(key=lambda pair: (pair[0], -pair[1]))
    base_prob = round(1.0 / n, 6)
    probs = [base_prob] * n
    probs[0] = round(max(1e-6, 1.0 - sum(probs[1:])), 6)

    scenarios: list[Scenario] = []
    for idx, ((mult, dur), prob) in enumerate(zip(samples, probs, strict=True), start=1):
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
