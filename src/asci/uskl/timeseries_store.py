"""
Time-Series Store for Port Baselines, AIS Vessel Calls, and Recovery Curves.
Backed by SQLite (with DuckDB compatibility) and calibrated to IMF PortWatch data.
"""

from __future__ import annotations

import math
import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from asci.core.registry import CanonicalEntityRegistry, EntityType, get_canonical_registry
from asci.uskl.forecasting import (
    PortForecastResult,
    fit_empirical_recovery_curve,
    forecast_port_calls,
)


@dataclass(frozen=True)
class PortObservation:
    """Single daily observation from AIS / IMF PortWatch."""

    entity_id: str
    obs_date: str
    vessel_calls: float
    teu_volume: float | None
    source: str = "IMF_PORTWATCH"
    teu_source: str | None = None


@dataclass(frozen=True)
class PortAnomaly:
    """Detected port arrival drop below baseline."""

    entity_id: str
    obs_date: str
    observed_calls: float
    baseline_calls: float
    observed_teu: float | None
    baseline_teu: float | None
    z_score: float
    drop_ratio: float


class TimeSeriesStore:
    """
    Time-Series Store storing operational baselines, daily throughput observations,
    anomaly detection metrics, and empirical post-event recovery trajectories.
    """

    def __init__(
        self,
        db_path: str | Path = ":memory:",
        registry: CanonicalEntityRegistry | None = None,
    ) -> None:
        self.db_path = str(db_path)
        self.registry = registry or get_canonical_registry()
        self._conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_db()
        self._seed_baselines()

    def _get_connection(self) -> sqlite3.Connection:
        return self._conn

    def _init_db(self) -> None:
        with self._get_connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS port_baselines (
                    entity_id TEXT PRIMARY KEY,
                    daily_vessel_calls REAL NOT NULL,
                    daily_teu_capacity REAL NOT NULL,
                    avg_dwell_time_days REAL NOT NULL,
                    anomaly_std_threshold REAL NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS recovery_curves (
                    entity_id TEXT NOT NULL,
                    hazard_type TEXT NOT NULL,
                    day_offset INTEGER NOT NULL,
                    capacity_multiplier REAL NOT NULL,
                    PRIMARY KEY (entity_id, hazard_type, day_offset)
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS daily_port_observations (
                    entity_id TEXT NOT NULL,
                    obs_date TEXT NOT NULL,
                    vessel_calls REAL NOT NULL,
                    teu_volume REAL,
                    source TEXT NOT NULL,
                    teu_source TEXT,
                    PRIMARY KEY (entity_id, obs_date)
                )
                """
            )
            columns = {row["name"]: row for row in conn.execute("PRAGMA table_info(daily_port_observations)")}
            if columns["teu_volume"]["notnull"]:
                # SQLite cannot remove NOT NULL in place. Copy all observations
                # transactionally so measured zero and unavailable remain distinct.
                conn.execute("ALTER TABLE daily_port_observations RENAME TO port_observations_legacy")
                conn.execute("CREATE TABLE daily_port_observations (entity_id TEXT NOT NULL, obs_date TEXT NOT NULL, vessel_calls REAL NOT NULL, teu_volume REAL, source TEXT NOT NULL, teu_source TEXT, PRIMARY KEY(entity_id,obs_date))")
                conn.execute("INSERT INTO daily_port_observations (entity_id,obs_date,vessel_calls,teu_volume,source) SELECT entity_id,obs_date,vessel_calls,teu_volume,source FROM port_observations_legacy")
                conn.execute("DROP TABLE port_observations_legacy")
            elif "teu_source" not in columns:
                conn.execute("ALTER TABLE daily_port_observations ADD COLUMN teu_source TEXT")
            conn.execute("UPDATE daily_port_observations SET teu_volume=NULL WHERE source='IMF_PORTWATCH_LIVE_VESSEL_CALLS_ONLY' AND teu_source IS NULL")
            conn.execute("UPDATE daily_port_observations SET teu_source=source WHERE teu_volume IS NOT NULL AND teu_source IS NULL")
            conn.commit()

    def _seed_baselines(self) -> None:
        """Seed empirical baselines calibrated to PortWatch and port authority publications."""
        baselines = [
            ("PORT_CHENNAI", 8.5, 6000.0, 1.8, 1.5),
            ("PORT_KAMARAJAR", 5.2, 4500.0, 2.1, 1.2),
            ("PORT_KATTUPALLI", 4.0, 3500.0, 1.9, 1.0),
            ("PORT_KRISHNAPATNAM", 4.8, 4000.0, 2.2, 1.1),
            ("PORT_VOC", 4.2, 3000.0, 2.4, 1.0),
            ("PORT_COCHIN", 4.5, 3500.0, 1.7, 1.2),
            ("PORT_NEW_MANGALORE", 3.2, 2500.0, 2.0, 0.9),
        ]
        with self._get_connection() as conn:
            seeded_ids: set[str] = set()
            # Registries built from public data carry measured baselines (IMF PortWatch mean daily
            # port calls, published TEU throughput). These take precedence over the constants above.
            for port_ent in self.registry.get_by_type(EntityType.PORT):
                measured_calls = port_ent.metadata.get("baseline_daily_vessel_calls")
                if measured_calls is None or port_ent.capacity_teu_per_day is None:
                    continue
                seeded_ids.add(port_ent.id)
                conn.execute(
                    """
                    INSERT OR IGNORE INTO port_baselines (
                        entity_id, daily_vessel_calls, daily_teu_capacity,
                        avg_dwell_time_days, anomaly_std_threshold
                    ) VALUES (?, ?, ?, ?, ?)
                    """,
                    (port_ent.id, float(measured_calls), float(port_ent.capacity_teu_per_day), 2.0,
                     max(0.35, round(float(measured_calls) ** 0.5, 3))),
                )
            for entity_id, calls, teu, dwell, std in baselines:
                if entity_id in seeded_ids:
                    continue
                if self.registry.validate_id(entity_id):
                    seeded_ids.add(entity_id)
                    conn.execute(
                        """
                        INSERT OR IGNORE INTO port_baselines (
                            entity_id, daily_vessel_calls, daily_teu_capacity,
                            avg_dwell_time_days, anomaly_std_threshold
                        ) VALUES (?, ?, ?, ?, ?)
                        """,
                        (entity_id, calls, teu, dwell, std),
                    )

            for port_ent in self.registry.get_by_type(EntityType.PORT):
                if port_ent.id not in seeded_ids:
                    cap = float(port_ent.capacity_teu_per_day or 3000.0)
                    calls = round(max(2.0, cap / 700.0), 1)
                    conn.execute(
                        """
                        INSERT OR IGNORE INTO port_baselines (
                            entity_id, daily_vessel_calls, daily_teu_capacity,
                            avg_dwell_time_days, anomaly_std_threshold
                        ) VALUES (?, ?, ?, ?, ?)
                        """,
                        (port_ent.id, calls, cap, 2.0, 1.0),
                    )

            recovery = [
                ("PORT_KAMARAJAR", "HAZARD_PORT", 1, 0.1),
                ("PORT_KAMARAJAR", "HAZARD_PORT", 2, 0.3),
                ("PORT_KAMARAJAR", "HAZARD_PORT", 3, 0.65),
                ("PORT_KAMARAJAR", "HAZARD_PORT", 4, 0.85),
                ("PORT_KAMARAJAR", "HAZARD_PORT", 5, 1.0),
                ("PORT_CHENNAI", "HAZARD_PORT", 1, 0.2),
                ("PORT_CHENNAI", "HAZARD_PORT", 2, 0.5),
                ("PORT_CHENNAI", "HAZARD_PORT", 3, 0.8),
                ("PORT_CHENNAI", "HAZARD_PORT", 4, 1.0),
            ]
            for entity_id, hazard, day, mult in recovery:
                if self.registry.validate_id(entity_id):
                    conn.execute(
                        """
                        INSERT OR IGNORE INTO recovery_curves (
                            entity_id, hazard_type, day_offset, capacity_multiplier
                        ) VALUES (?, ?, ?, ?)
                        """,
                        (entity_id, hazard, day, mult),
                    )
            conn.commit()

    def get_baseline_throughput(self, entity_id: str) -> float:
        """Return expected daily TEU throughput."""
        with self._get_connection() as conn:
            row = conn.execute(
                "SELECT daily_teu_capacity FROM port_baselines WHERE entity_id = ?",
                (entity_id,),
            ).fetchone()
            if row:
                return float(row["daily_teu_capacity"])
            return 3000.0

    def get_baseline_record(self, entity_id: str) -> dict[str, Any] | None:
        """Return baseline calls, TEU capacity, dwell time, and std threshold for an entity."""
        with self._get_connection() as conn:
            row = conn.execute(
                "SELECT * FROM port_baselines WHERE entity_id = ?",
                (entity_id,),
            ).fetchone()
            return dict(row) if row else None

    def get_recovery_curve(self, entity_id: str, hazard_type: str) -> list[float]:
        """Return empirical capacity multiplier recovery trajectory across days."""
        with self._get_connection() as conn:
            rows = conn.execute(
                """
                SELECT capacity_multiplier FROM recovery_curves
                WHERE entity_id = ? AND hazard_type = ?
                ORDER BY day_offset ASC
                """,
                (entity_id, hazard_type),
            ).fetchall()
            if rows:
                return [float(r["capacity_multiplier"]) for r in rows]
            return [0.2, 0.5, 0.75, 0.9, 1.0]

    def forecast_entity_calls(
        self,
        entity_id: str,
        horizon_days: int = 7,
        window_days: int = 90,
    ) -> PortForecastResult:
        """Fit Holt-Winters + 90% split-conformal forecast on recent PortWatch vessel calls."""
        obs = self.query_recent_series(entity_id, window_days=window_days)
        return forecast_port_calls(entity_id, obs, horizon_days=horizon_days)

    def get_empirical_recovery_distribution(
        self,
        entity_id: str,
        hazard_type: str,
        window_days: int = 90,
    ) -> dict[str, Any]:
        """Return empirical PortWatch drop-recovery episodes + residual CV, falling back to priors."""
        obs = self.query_recent_series(entity_id, window_days=window_days)
        mean_curve, episodes = fit_empirical_recovery_curve(obs)
        fc = forecast_port_calls(entity_id, obs, horizon_days=7)
        if obs:
            mean_calls = sum(o.vessel_calls for o in obs) / len(obs)
            residual_cv = round(min(1.0, fc.residual_std / max(0.5, mean_calls)), 4)
        else:
            residual_cv = 0.15

        prior_curve = self.get_recovery_curve(entity_id, hazard_type)
        if mean_curve:
            return {
                "curve": mean_curve,
                "episodes": episodes,
                "residual_cv": residual_cv,
                "source": "empirical_portwatch",
            }
        return {
            "curve": prior_curve,
            "episodes": [],
            "residual_cv": residual_cv,
            "source": "calibrated_prior",
        }

    def record_realized_outcome(
        self,
        entity_id: str,
        hazard_type: str,
        day_offset: int,
        observed_teu: float,
        vessel_calls: float = 0.0,
        obs_date: str = "",
    ) -> dict[str, Any]:
        """
        Record realized post-event port throughput & vessel calls, recalibrating
        empirical recovery curves and logging daily observations (Feedback Loop L1).
        """
        if not self.registry.validate_id(entity_id):
            raise ValueError(f"Unknown canonical entity ID '{entity_id}'.")

        baseline_teu = self.get_baseline_throughput(entity_id)
        realized_multiplier = round(min(2.0, observed_teu / max(1.0, baseline_teu)), 4)
        deviation_pct = round((realized_multiplier - 1.0) * 100.0, 2)

        with self._get_connection() as conn:
            # Check existing curve for this day_offset
            existing_row = conn.execute(
                """
                SELECT capacity_multiplier FROM recovery_curves
                WHERE entity_id = ? AND hazard_type = ? AND day_offset = ?
                """,
                (entity_id, hazard_type, day_offset),
            ).fetchone()

            if existing_row:
                blended_mult = round((float(existing_row["capacity_multiplier"]) + realized_multiplier) / 2.0, 4)
            else:
                blended_mult = realized_multiplier

            conn.execute(
                """
                INSERT OR REPLACE INTO recovery_curves (
                    entity_id, hazard_type, day_offset, capacity_multiplier
                ) VALUES (?, ?, ?, ?)
                """,
                (entity_id, hazard_type, day_offset, blended_mult),
            )

            # Record daily port observation
            eff_date = obs_date or datetime.now(UTC).strftime("%Y-%m-%d")
            conn.execute(
                """
                INSERT OR REPLACE INTO daily_port_observations (
                    entity_id, obs_date, vessel_calls, teu_volume, source, teu_source
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (entity_id, eff_date, vessel_calls, observed_teu, "REALIZED_OUTCOME_FEEDBACK_L1", "REALIZED_OUTCOME_FEEDBACK_L1"),
            )
            conn.commit()

        return {
            "entity_id": entity_id,
            "hazard_type": hazard_type,
            "day_offset": day_offset,
            "observed_teu": observed_teu,
            "baseline_teu": baseline_teu,
            "realized_multiplier": blended_mult,
            "deviation_pct": deviation_pct,
            "updated_recovery_curve": self.get_recovery_curve(entity_id, hazard_type),
        }

    def ingest_observations(self, observations: list[PortObservation]) -> int:
        """Persist daily AIS/PortWatch observations after validating canonical entity IDs."""
        for obs in observations:
            if not math.isfinite(obs.vessel_calls) or obs.vessel_calls < 0 or (
                obs.teu_volume is not None and (not math.isfinite(obs.teu_volume) or obs.teu_volume < 0)
            ):
                raise ValueError("Observations must contain finite, nonnegative measurements")
            if not self.registry.validate_id(obs.entity_id):
                raise ValueError(
                    f"Port observation references ungrounded entity ID '{obs.entity_id}'."
                )

        with self._get_connection() as conn:
            for obs in observations:
                conn.execute(
                    """
                    INSERT INTO daily_port_observations (
                        entity_id, obs_date, vessel_calls, teu_volume, source, teu_source
                    ) VALUES (?, ?, ?, ?, ?, ?)
                    ON CONFLICT(entity_id,obs_date) DO UPDATE SET
                        vessel_calls=excluded.vessel_calls,
                        source=excluded.source,
                        teu_volume=COALESCE(excluded.teu_volume,daily_port_observations.teu_volume),
                        teu_source=CASE WHEN excluded.teu_volume IS NOT NULL THEN excluded.teu_source
                                        ELSE daily_port_observations.teu_source END
                    """,
                    (obs.entity_id, obs.obs_date, obs.vessel_calls, obs.teu_volume, obs.source,
                     (obs.teu_source or obs.source) if obs.teu_volume is not None else None),
                )
            conn.commit()
        return len(observations)

    def query_recent_series(self, entity_id: str, window_days: int = 14) -> list[PortObservation]:
        """Retrieve recent daily port observations sorted chronologically ascending."""
        with self._get_connection() as conn:
            rows = conn.execute(
                """
                SELECT entity_id, obs_date, vessel_calls, teu_volume, source, teu_source
                FROM daily_port_observations
                WHERE entity_id = ?
                ORDER BY obs_date DESC
                LIMIT ?
                """,
                (entity_id, window_days),
            ).fetchall()
        obs_list = [
            PortObservation(
                entity_id=r["entity_id"],
                obs_date=r["obs_date"],
                vessel_calls=float(r["vessel_calls"]),
                teu_volume=float(r["teu_volume"]) if r["teu_volume"] is not None else None,
                source=r["source"],
                teu_source=r["teu_source"],
            )
            for r in rows
        ]
        obs_list.reverse()
        return obs_list

    def detect_anomalies(
        self,
        z_threshold: float = -2.0,
        min_drop_ratio: float = 0.35,
    ) -> list[PortAnomaly]:
        """
        Scan latest daily observations per port against rolling/baseline vessel call norms.
        Flags drops where z_score <= z_threshold and drop_ratio >= min_drop_ratio.
        """
        with self._get_connection() as conn:
            entity_rows = conn.execute(
                "SELECT DISTINCT entity_id FROM daily_port_observations ORDER BY entity_id ASC"
            ).fetchall()

        anomalies: list[PortAnomaly] = []
        for erow in entity_rows:
            entity_id = erow["entity_id"]
            series = self.query_recent_series(entity_id, window_days=30)
            if not series:
                continue

            latest = series[-1]
            baseline = self.get_baseline_record(entity_id)

            # Use historical window before latest if >= 3 points exist, else fall back to calibrated baseline
            prior = series[:-1]
            if len(prior) >= 3:
                mean_calls = sum(p.vessel_calls for p in prior) / len(prior)
                measured_teu = [p.teu_volume for p in prior if p.teu_volume is not None]
                mean_teu = sum(measured_teu) / len(measured_teu) if measured_teu else None
                variance = sum((p.vessel_calls - mean_calls) ** 2 for p in prior) / len(prior)
                std_calls = max(0.35, math.sqrt(variance))
            elif baseline:
                mean_calls = float(baseline["daily_vessel_calls"])
                mean_teu = float(baseline["daily_teu_capacity"])
                std_calls = max(0.35, float(baseline["anomaly_std_threshold"]))
            else:
                continue

            if mean_calls <= 0.0:
                continue

            z_score = round((latest.vessel_calls - mean_calls) / std_calls, 3)
            drop_ratio = round(max(0.0, 1.0 - (latest.vessel_calls / mean_calls)), 3)

            if z_score <= z_threshold and drop_ratio >= min_drop_ratio:
                anomalies.append(
                    PortAnomaly(
                        entity_id=entity_id,
                        obs_date=latest.obs_date,
                        observed_calls=latest.vessel_calls,
                        baseline_calls=round(mean_calls, 2),
                        observed_teu=latest.teu_volume,
                        baseline_teu=round(mean_teu, 2) if mean_teu is not None else None,
                        z_score=z_score,
                        drop_ratio=drop_ratio,
                    )
                )

        anomalies.sort(key=lambda a: a.z_score)
        return anomalies
