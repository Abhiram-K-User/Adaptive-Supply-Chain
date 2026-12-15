"""
Live Market FX, Weather-Coupled Speeds, and Traffic Flow Telemetry (Workstream 3).

Dynamically updates corridor edge costs (`base_cost_per_teu`), transit times (`transit_time_hrs`),
and effective link capacities (`capacity_teu_per_day`) on `CorridorGraphStore` using:
  1. Live ECB USD/INR reference exchange rates via Frankfurter API (`api.frankfurter.app`).
  2. Live Open-Meteo endpoint weather telemetry (`rain_mm`, `wind_kmh`, `alert_color`).
  3. Optional TomTom Traffic Flow v4 congestion speed ratios (`TOMTOM_API_KEY`) & diesel surcharge.

Idempotent: seed edge baselines (`_seed_*`) are snapshot once so repeated syncs never compound.
"""

from __future__ import annotations

import json
import logging
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

from asci.uskl.graph_store import CorridorGraphStore

logger = logging.getLogger(__name__)

FRANKFURTER_FX_URL = "https://api.frankfurter.app/latest?from=USD&to=INR"
TOMTOM_FLOW_URL = "https://api.tomtom.com/traffic/services/4/flowSegmentData/absolute/10/json"
DEFAULT_BUILD_USD_INR = 92.42


def _load_build_fx(sources_path: Path | None = None) -> tuple[float, str]:
    candidates = (
        [sources_path]
        if sources_path is not None
        else [
            Path(__file__).resolve().parents[3] / "data" / "seeds" / "india_sources.json",
            Path.cwd() / "data" / "seeds" / "india_sources.json",
            Path.cwd() / "asci-core" / "data" / "seeds" / "india_sources.json",
        ]
    )
    for path in candidates:
        if path and path.is_file():
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                fx = data.get("fx") or {}
                rate = float(fx.get("usd_inr") or DEFAULT_BUILD_USD_INR)
                date = str(fx.get("date") or "seed")
                return rate, date
            except Exception:
                break
    return DEFAULT_BUILD_USD_INR, "seed"


class LiveCorridorTelemetry:
    """
    Runtime market FX, weather-coupled speed/cost, and optional traffic flow adjuster.
    """

    def __init__(
        self,
        network_scale: str = "v2_india",
        http_client: httpx.Client | None = None,
        timeout_sec: float = 5.0,
        fx_ttl_sec: float = 3600.0,
        sources_path: Path | None = None,
    ) -> None:
        self.network_scale = network_scale
        self._injected_http = http_client
        self.timeout_sec = timeout_sec
        self.fx_ttl_sec = fx_ttl_sec

        build_rate, build_date = _load_build_fx(sources_path)
        self.build_usd_inr = build_rate
        self.live_usd_inr = build_rate
        self.fx_date = build_date
        self.fx_source = "seed"
        self.fx_fetched_at: str | None = None
        self._fx_fetched_mono: float | None = None

        raw_diesel = os.environ.get("ASCI_DIESEL_SURCHARGE_PCT", "0.0")
        try:
            diesel_pct = float(raw_diesel)
        except ValueError:
            diesel_pct = 0.0
        self.diesel_surcharge_pct = max(-20.0, min(50.0, diesel_pct))

        self.weather_adjusted_edges = 0
        self.traffic_adjusted_edges = 0
        self.traffic_provider = "weather_coupled_osrm"
        self.last_error: str | None = None
        self._traffic_cache: dict[tuple[float, float], tuple[float | None, float]] = {}

    def _network_allowed(self) -> bool:
        if self._injected_http is not None:
            return True
        if os.environ.get("ASCI_OFFLINE", "").strip().lower() in ("1", "true", "yes"):
            return False
        if "PYTEST_CURRENT_TEST" in os.environ:
            return False
        return True

    @property
    def fx_scale_factor(self) -> float:
        if self.network_scale != "v2_india" or self.live_usd_inr <= 0.0:
            return 1.0
        return round(self.build_usd_inr / self.live_usd_inr, 6)

    @property
    def cost_multiplier(self) -> float:
        return round(self.fx_scale_factor * (1.0 + self.diesel_surcharge_pct / 100.0), 6)

    @property
    def mode(self) -> str:
        return f"{self.fx_source}+{self.traffic_provider}"

    def _http_get_json(self, url: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        if self._injected_http is not None:
            resp = self._injected_http.get(url, params=params, timeout=self.timeout_sec)
            resp.raise_for_status()
            return dict(resp.json())
        with httpx.Client(timeout=self.timeout_sec, follow_redirects=True) as client:
            resp = client.get(url, params=params)
            resp.raise_for_status()
            return dict(resp.json())

    def refresh_fx(self, force: bool = False) -> dict[str, Any]:
        """Fetch live USD/INR reference rate from ECB Frankfurter API with TTL & safe fallback."""
        self.last_error = None
        if not self._network_allowed():
            return self.summary()
        if (
            not force
            and self._fx_fetched_mono is not None
            and (time.monotonic() - self._fx_fetched_mono) < self.fx_ttl_sec
        ):
            return self.summary()

        try:
            payload = self._http_get_json(FRANKFURTER_FX_URL)
            inr_rate = float(payload["rates"]["INR"])
            if inr_rate <= 0.0:
                raise ValueError(f"Invalid INR rate: {inr_rate}")
            self.live_usd_inr = round(inr_rate, 4)
            self.fx_date = str(payload.get("date") or datetime.now(UTC).strftime("%Y-%m-%d"))
            self.fx_source = "ecb_frankfurter_live"
            self.fx_fetched_at = datetime.now(UTC).isoformat()
            self._fx_fetched_mono = time.monotonic()
        except Exception as exc:
            self.last_error = f"FX refresh failed ({type(exc).__name__}): {exc}"
            logger.warning("%s", self.last_error)
        return self.summary()

    @staticmethod
    def _alert_rank(w: dict[str, Any] | None) -> int:
        if not w:
            return 0
        color = str(w.get("alert_color") or "GREEN").upper()
        rain = float(w.get("rain_mm") or 0.0)
        wind = float(w.get("wind_kmh") or 0.0)
        if color == "RED" or rain >= 120.0 or wind >= 80.0:
            return 3
        if color == "ORANGE" or rain >= 65.0 or wind >= 60.0:
            return 2
        if color == "YELLOW" or rain >= 25.0 or wind >= 40.0:
            return 1
        return 0

    @classmethod
    def weather_edge_factors(
        cls,
        mode: str,
        w_u: dict[str, Any] | None,
        w_v: dict[str, Any] | None,
    ) -> tuple[float, float, float]:
        """
        Compute `(speed_factor, capacity_factor, cost_surcharge_factor)` from endpoint weather.
        """
        level = max(cls._alert_rank(w_u), cls._alert_rank(w_v))
        is_rail = "RAIL" in str(mode).upper()
        if level >= 3:
            return (0.85, 0.88, 1.05) if is_rail else (0.55, 0.60, 1.18)
        if level == 2:
            return (0.93, 0.95, 1.02) if is_rail else (0.72, 0.78, 1.10)
        if level == 1:
            return (1.0, 1.0, 1.0) if is_rail else (0.86, 0.90, 1.04)
        return (1.0, 1.0, 1.0)

    def fetch_tomtom_speed_ratio(self, lat: float, lon: float) -> float | None:
        """Query optional TomTom Traffic Flow API v4 and return `currentSpeed / freeFlowSpeed`."""
        api_key = os.environ.get("TOMTOM_API_KEY", "").strip()
        if not api_key or not self._network_allowed():
            return None

        cache_key = (round(lat, 3), round(lon, 3))
        cached = self._traffic_cache.get(cache_key)
        if cached and (time.monotonic() - cached[1]) < 900.0:
            return cached[0]

        try:
            payload = self._http_get_json(
                TOMTOM_FLOW_URL,
                params={"point": f"{lat:.5f},{lon:.5f}", "key": api_key},
            )
            seg = payload.get("flowSegmentData") or {}
            curr_spd = float(seg.get("currentSpeed") or 0.0)
            free_spd = float(seg.get("freeFlowSpeed") or 0.0)
            if curr_spd <= 0.0 or free_spd <= 0.0:
                self._traffic_cache[cache_key] = (None, time.monotonic())
                return None
            ratio = round(max(0.30, min(1.0, curr_spd / free_spd)), 4)
            self._traffic_cache[cache_key] = (ratio, time.monotonic())
            return ratio
        except Exception as exc:
            # Negative-cache HTTP 400/404 (e.g. off-road coordinates) so we don't retry them
            if isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code in (400, 404):
                self._traffic_cache[cache_key] = (None, time.monotonic())
            safe_msg = re.sub(r"([?&]key=)[^&\s'\"]+", r"\1***", str(exc))
            self.last_error = f"TomTom traffic failed ({type(exc).__name__}): {safe_msg}"
            logger.warning("%s", self.last_error)
            return None

    def _node_coords(self, graph_store: CorridorGraphStore, node_id: str) -> tuple[float, float] | None:
        nodes = graph_store.graph.nodes
        nd = dict(nodes[node_id]) if node_id in nodes else {}
        if ("latitude" not in nd or "longitude" not in nd) and graph_store._registry.validate_id(node_id):
            ent = graph_store._registry.get(node_id)
            return float(ent.latitude), float(ent.longitude)
        if "latitude" in nd and "longitude" in nd:
            return float(nd["latitude"]), float(nd["longitude"])
        return None

    def apply_to_graph_store(
        self,
        graph_store: CorridorGraphStore,
        weather_telemetry: list[dict[str, Any]] | None = None,
        *,
        enable_traffic: bool = True,
    ) -> dict[str, Any]:
        """Idempotently scale graph edge costs, transit times, and capacities from `_seed_*` baselines."""
        weather_by_node = {str(w["entity_id"]): w for w in (weather_telemetry or []) if w.get("entity_id")}
        tomtom_key = os.environ.get("TOMTOM_API_KEY", "").strip()
        traffic_hits = 0
        weather_hits = 0

        # Pre-fetch TomTom ratios once per unique road endpoint (concurrently when live)
        node_ratios: dict[str, float] = {}
        if enable_traffic and tomtom_key and self._network_allowed():
            unique_coords: dict[str, tuple[float, float]] = {}
            for u, v, _key, data in graph_store.graph.edges(keys=True, data=True):
                if "RAIL" in str(data.get("mode", "ROAD")).upper():
                    continue
                for nid in (str(u), str(v)):
                    if nid not in unique_coords:
                        coords = self._node_coords(graph_store, nid)
                        if coords is not None:
                            unique_coords[nid] = coords
            items = list(unique_coords.items())
            if self._injected_http is None and len(items) > 1:
                with ThreadPoolExecutor(max_workers=8) as pool:
                    results = pool.map(lambda it: (it[0], self.fetch_tomtom_speed_ratio(it[1][0], it[1][1])), items)
                    for nid, ratio in results:
                        if ratio is not None:
                            node_ratios[nid] = ratio
            else:
                for nid, (lat, lon) in items:
                    ratio = self.fetch_tomtom_speed_ratio(lat, lon)
                    if ratio is not None:
                        node_ratios[nid] = ratio

        for u, v, _key, data in graph_store.graph.edges(keys=True, data=True):
            if "_seed_base_cost_per_teu" not in data:
                data["_seed_base_cost_per_teu"] = float(data.get("base_cost_per_teu", 10.0))
            if "_seed_transit_time_hrs" not in data:
                data["_seed_transit_time_hrs"] = float(data.get("transit_time_hrs", 1.0))
            if "_seed_capacity_teu_per_day" not in data:
                data["_seed_capacity_teu_per_day"] = float(data.get("capacity_teu_per_day", 1000.0))

            seed_cost = float(data["_seed_base_cost_per_teu"])
            seed_time = float(data["_seed_transit_time_hrs"])
            seed_cap = float(data["_seed_capacity_teu_per_day"])
            mode = str(data.get("mode", "ROAD"))

            spd_factor, cap_factor, weather_cost_factor = self.weather_edge_factors(
                mode,
                weather_by_node.get(str(u)),
                weather_by_node.get(str(v)),
            )
            if spd_factor < 1.0 or cap_factor < 1.0 or weather_cost_factor > 1.0:
                weather_hits += 1

            traffic_ratio = 1.0
            if enable_traffic and tomtom_key and "RAIL" not in mode.upper():
                r_u = node_ratios.get(str(u))
                r_v = node_ratios.get(str(v))
                if r_u is not None and r_v is not None:
                    traffic_ratio = round((r_u + r_v) / 2.0, 4)
                    traffic_hits += 1
                elif r_u is not None or r_v is not None:
                    traffic_ratio = float(r_u if r_u is not None else r_v)
                    traffic_hits += 1

            effective_speed = max(0.20, spd_factor * traffic_ratio)
            data["base_cost_per_teu"] = round(seed_cost * self.cost_multiplier * weather_cost_factor, 2)
            data["transit_time_hrs"] = round(seed_time / effective_speed, 2)
            data["capacity_teu_per_day"] = round(seed_cap * cap_factor, 1)

        self.weather_adjusted_edges = weather_hits
        self.traffic_adjusted_edges = traffic_hits
        self.traffic_provider = "tomtom_live" if traffic_hits > 0 else "weather_coupled_osrm"
        return self.summary()

    def summary(self) -> dict[str, Any]:
        return {
            "network_scale": self.network_scale,
            "build_usd_inr": self.build_usd_inr,
            "live_usd_inr": self.live_usd_inr,
            "fx_date": self.fx_date,
            "fx_source": self.fx_source,
            "fx_scale_factor": self.fx_scale_factor,
            "diesel_surcharge_pct": self.diesel_surcharge_pct,
            "cost_multiplier": self.cost_multiplier,
            "weather_adjusted_edges": self.weather_adjusted_edges,
            "traffic_adjusted_edges": self.traffic_adjusted_edges,
            "traffic_provider": self.traffic_provider,
            "fx_fetched_at": self.fx_fetched_at,
            "last_error": self.last_error,
        }
