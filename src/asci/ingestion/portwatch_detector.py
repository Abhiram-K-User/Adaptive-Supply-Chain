"""
IMF PortWatch AIS Anomaly Detector.
Ingests daily port call volume series into TimeSeriesStore and emits RawSignals
when vessel calls drop significantly below calibrated port baselines.
"""

from __future__ import annotations

import csv
import math
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx

from asci.core.registry import CanonicalEntityRegistry, get_canonical_registry
from asci.core.state import DisruptionEventType, RawSignal, TrustTier
from asci.ingestion.base import default_feeds_dir
from asci.uskl.timeseries_store import PortAnomaly, PortObservation, TimeSeriesStore

PORTWATCH_ARCGIS_URL = (
    "https://services9.arcgis.com/weJ1QsnbMYJlCHdG/arcgis/rest/services/"
    "Daily_Ports_Data/FeatureServer/0/query"
)
_PORTWATCH_NAME_TO_ID: dict[str, str] = {
    "chennai": "PORT_CHENNAI",
    "chennai (madras)": "PORT_CHENNAI",
    "ennore": "PORT_KAMARAJAR",
    "kamarajar": "PORT_KAMARAJAR",
    "kamarajar port": "PORT_KAMARAJAR",
    "kattupalli": "PORT_KATTUPALLI",
    "krishnapatnam": "PORT_KRISHNAPATNAM",
    "krishnapatnam port": "PORT_KRISHNAPATNAM",
    "tuticorin": "PORT_VOC",
    "cochin": "PORT_COCHIN",
    "kochi": "PORT_COCHIN",
    "kochi (chochin)": "PORT_COCHIN",
    "new mangalore": "PORT_NEW_MANGALORE",
}
# PortWatch ids used by the South India benchmark registries (which carry no portwatch_id metadata).
_LEGACY_PORTID_TO_ID: dict[str, str] = {
    "port235": "PORT_CHENNAI", "port534": "PORT_KAMARAJAR", "port1331": "PORT_VOC",
    "port583": "PORT_COCHIN", "port599": "PORT_KRISHNAPATNAM", "port811": "PORT_NEW_MANGALORE",
}


def portid_map(registry: CanonicalEntityRegistry) -> dict[str, str]:
    """PortWatch portid -> canonical entity id, from registry metadata or the legacy name table."""
    mapped = {
        str(e.metadata["portwatch_id"]): e.id
        for e in registry.all_entities().values()
        if e.metadata.get("portwatch_id")
    }
    return mapped or dict(_LEGACY_PORTID_TO_ID)


class PortWatchAnomalyDetector:
    """Detects significant AIS vessel arrival drops relative to baseline port norms."""

    def __init__(
        self,
        timeseries_store: TimeSeriesStore | None = None,
        registry: CanonicalEntityRegistry | None = None,
        fallback_path: str | Path | None = None,
        timeout_sec: float | None = None,
    ) -> None:
        self.registry = registry or get_canonical_registry()
        self.timeseries_store = timeseries_store or TimeSeriesStore(registry=self.registry)
        self.fallback_path = (
            Path(fallback_path)
            if fallback_path
            else default_feeds_dir() / "portwatch_daily_sample.csv"
        )
        env_timeout = os.environ.get("ASCI_FEED_TIMEOUT_SECONDS")
        self.timeout_sec = (
            timeout_sec
            if timeout_sec is not None
            else (float(env_timeout) if env_timeout else 6.0)
        )
        self.api_url = os.environ.get("ASCI_PORTWATCH_API_URL") or PORTWATCH_ARCGIS_URL
        self.last_fetch_mode: str = "uninitialized"
        self.last_error: str | None = None
        self.last_fetched_at: str | None = None
        self.last_observation_count: int = 0

    def load_csv_observations(self, csv_path: str | Path | None = None) -> list[PortObservation]:
        """Parse PortWatch daily CSV series into PortObservation records."""
        path = Path(csv_path) if csv_path else self.fallback_path
        if not path.exists():
            return []

        observations: list[PortObservation] = []
        with open(path, encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                entity_id = row["entity_id"].strip()
                if not self.registry.validate_id(entity_id):
                    continue
                observations.append(
                    PortObservation(
                        entity_id=entity_id,
                        obs_date=row["obs_date"].strip(),
                        vessel_calls=float(row["vessel_calls"]),
                        teu_volume=float(row["teu_volume"]),
                        source="IMF_PORTWATCH",
                    )
                )
        return observations

    def _portid_map(self) -> dict[str, str]:
        """PortWatch portid -> canonical entity id, from registry metadata or the legacy name table."""
        return portid_map(self.registry)

    def _fetch_live_arcgis_observations(self) -> list[PortObservation]:
        """Live IMF PortWatch ArcGIS query for every registry port with a PortWatch id."""
        id_map = self._portid_map()
        port_ids = ",".join(f"'{pid}'" for pid in sorted(id_map))
        default_days = 60 if len(id_map) > 8 else 90  # keep 16 ports * 60d (~960 rows) under 2,000-row ArcGIS limit
        try:
            env_days = int(os.environ.get("ASCI_PORTWATCH_WINDOW_DAYS") or default_days)
        except ValueError:
            env_days = default_days
        days = max(14, min(90, env_days))
        resp = httpx.get(
            self.api_url,
            params={
                "where": f"portid IN ({port_ids}) "
                f"AND date >= timestamp '{(datetime.now(UTC) - timedelta(days=days)).strftime('%Y-%m-%d')} 00:00:00'",
                "outFields": "portid,portname,date,portcalls",
                "orderByFields": "date DESC,portname ASC",
                "resultRecordCount": "2000",
                "f": "json",
            },
            headers={"User-Agent": "ASCI-Control-Tower/2.0"},
            timeout=self.timeout_sec,
        )
        resp.raise_for_status()
        payload: dict[str, Any] = resp.json()
        if not isinstance(payload, dict) or not isinstance(payload.get("features"), list):
            raise ValueError("PortWatch response must contain a feature list")
        if "error" in payload:
            raise ValueError(f"PortWatch API error: {payload['error']}")
        if payload.get("exceededTransferLimit"):
            raise ValueError("PortWatch response truncated; narrow the date window")

        observations: list[PortObservation] = []
        for feat in payload.get("features", []):
            attrs = feat.get("attributes", {}) if isinstance(feat, dict) else {}
            if not isinstance(attrs, dict):
                continue
            pname = str(attrs.get("portname") or "").strip().lower()
            entity_id = id_map.get(str(attrs.get("portid") or "")) or _PORTWATCH_NAME_TO_ID.get(pname)
            if not entity_id or not self.registry.validate_id(entity_id):
                continue

            raw_date = attrs.get("date")
            if isinstance(raw_date, (int, float)):
                obs_date = datetime.fromtimestamp(float(raw_date) / 1000.0, tz=UTC).strftime(
                    "%Y-%m-%d"
                )
            elif isinstance(raw_date, str) and raw_date.strip():
                obs_date = raw_date.strip()[:10]
            else:
                continue

            calls = float(attrs.get("portcalls") or 0.0)
            if not math.isfinite(calls) or calls < 0:
                raise ValueError("PortWatch returned invalid vessel calls")
            # PortWatch cargo fields are metric tonnes, not TEU. Do not convert
            # or present them as measured container throughput. The TEU field is
            # explicitly unavailable here, rather than a false zero throughput.
            observations.append(
                PortObservation(
                    entity_id=entity_id,
                    obs_date=obs_date,
                    vessel_calls=calls,
                    teu_volume=None,
                    source="IMF_PORTWATCH_LIVE_VESSEL_CALLS_ONLY",
                )
            )
        return observations

    def fetch(self, use_fallback: bool = True, *, allow_fallback: bool = True) -> list[RawSignal]:
        """Ingest live or fallback PortWatch observations and emit anomaly signals."""
        observations: list[PortObservation] = []
        self.last_error = None

        if not use_fallback:
            try:
                observations = self._fetch_live_arcgis_observations()
                if observations:
                    self.last_fetch_mode = "live"
                else:
                    self.last_error = "PortWatch live query returned 0 matching rows"
            except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
                self.last_error = f"{type(exc).__name__}: {exc}"
                observations = []

        if not observations:
            if not use_fallback and not allow_fallback:
                self.last_fetch_mode = "unavailable"
                self.last_observation_count = 0
                self.last_fetched_at = datetime.now(UTC).isoformat()
                return []
            self.last_fetch_mode = "fallback"
            observations = self.load_csv_observations()

        self.last_fetched_at = datetime.now(UTC).isoformat()
        self.last_observation_count = len(observations)
        if not observations:
            return []

        self.timeseries_store.ingest_observations(observations)
        anomalies = self.timeseries_store.detect_anomalies(z_threshold=-2.0, min_drop_ratio=0.35)
        return [self.anomaly_to_signal(a) for a in anomalies]

    def anomaly_to_signal(self, anomaly: PortAnomaly) -> RawSignal:
        """Convert a statistical port drop anomaly into an untrusted RawSignal container."""
        entity = self.registry.get(anomaly.entity_id)
        severity = min(0.95, max(0.35, round(anomaly.drop_ratio, 2)))
        pct_drop = round(anomaly.drop_ratio * 100.0, 1)

        try:
            pub_dt = datetime.fromisoformat(f"{anomaly.obs_date}T12:00:00+00:00")
        except ValueError:
            pub_dt = datetime.now(UTC)

        headline = (
            f"PortWatch Anomaly: {entity.name} vessel calls dropped {pct_drop}% "
            f"({anomaly.observed_calls} vs baseline {anomaly.baseline_calls})"
        )
        body = (
            f"IMF PortWatch AIS monitoring flagged an abrupt arrival contraction at {entity.name} "
            f"({anomaly.entity_id}) on {anomaly.obs_date}: observed {anomaly.observed_calls} vessel calls "
            f"compared to rolling baseline {anomaly.baseline_calls} calls "
            f"(z-score {anomaly.z_score})."
        )

        return RawSignal(
            signal_id=f"SIG_PW_{anomaly.entity_id}_{anomaly.obs_date}",
            source_feed="IMF_PORTWATCH",
            trust_tier=TrustTier.TIER_A,
            raw_headline=headline,
            raw_text=body,
            published_at=pub_dt,
            latitude=entity.latitude,
            longitude=entity.longitude,
            hint_entity_id=entity.id,
            hint_event_type=DisruptionEventType.HAZARD_PORT,
            hint_severity=severity,
            hint_duration_days=3.0 if severity >= 0.7 else 2.0,
            metadata={
                "z_score": anomaly.z_score,
                "drop_ratio": anomaly.drop_ratio,
                "obs_date": anomaly.obs_date,
            },
        )

