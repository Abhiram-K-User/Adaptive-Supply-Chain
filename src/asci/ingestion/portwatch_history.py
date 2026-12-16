"""
Full IMF PortWatch daily port-call history (2019 onward) for every registry port.

Used to calibrate port baselines and recovery curves from measured data instead of seeded constants.
The ArcGIS service returns at most 1,000 rows per request, so each port is paged with resultOffset.
"""

from __future__ import annotations

import math
import os
from datetime import UTC, datetime

import httpx

from asci.core.registry import CanonicalEntityRegistry
from asci.ingestion.portwatch_detector import PORTWATCH_ARCGIS_URL, portid_map
from asci.uskl.timeseries_store import PortObservation

HISTORY_SOURCE = "IMF_PORTWATCH_HISTORY_VESSEL_CALLS_ONLY"
_PAGE_SIZE = 1000
_MAX_PAGES_PER_PORT = 12  # ~12k days: far beyond the 2019+ archive, guards against runaway paging


def fetch_portwatch_history(
    registry: CanonicalEntityRegistry,
    since: str = "2019-01-01",
    timeout_sec: float | None = None,
    client: httpx.Client | None = None,
) -> tuple[list[PortObservation], dict[str, str]]:
    """
    Return `(observations, errors_by_port)`. A port that fails is reported, never silently replaced
    with sample data; other ports still load.
    """
    env_timeout = os.environ.get("ASCI_FEED_TIMEOUT_SECONDS")
    timeout = timeout_sec if timeout_sec is not None else max(15.0, float(env_timeout) if env_timeout else 15.0)
    url = os.environ.get("ASCI_PORTWATCH_API_URL") or PORTWATCH_ARCGIS_URL
    id_map = portid_map(registry)

    owns_client = client is None
    http = client or httpx.Client(timeout=timeout, headers={"User-Agent": "ASCI-Control-Tower/2.0"})
    observations: list[PortObservation] = []
    errors: dict[str, str] = {}
    try:
        for portid, entity_id in sorted(id_map.items()):
            if not registry.validate_id(entity_id):
                continue
            try:
                for page in range(_MAX_PAGES_PER_PORT):
                    resp = http.get(url, params={
                        "where": f"portid = '{portid}' AND date >= timestamp '{since} 00:00:00'",
                        "outFields": "portid,date,portcalls",
                        "orderByFields": "date ASC",
                        "resultOffset": str(page * _PAGE_SIZE),
                        "resultRecordCount": str(_PAGE_SIZE),
                        "f": "json",
                    })
                    resp.raise_for_status()
                    payload = resp.json()
                    if "error" in payload:
                        raise ValueError(f"PortWatch API error: {payload['error']}")
                    features = payload.get("features") or []
                    for feat in features:
                        attrs = feat.get("attributes") or {}
                        raw_date = attrs.get("date")
                        if isinstance(raw_date, (int, float)):
                            obs_date = datetime.fromtimestamp(float(raw_date) / 1000.0, tz=UTC).strftime("%Y-%m-%d")
                        elif isinstance(raw_date, str) and raw_date.strip():
                            obs_date = raw_date.strip()[:10]
                        else:
                            continue
                        calls = float(attrs.get("portcalls") or 0.0)
                        if math.isfinite(calls) and calls >= 0:
                            observations.append(PortObservation(entity_id, obs_date, calls, None, HISTORY_SOURCE))
                    if len(features) < _PAGE_SIZE and not payload.get("exceededTransferLimit"):
                        break
            except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
                errors[entity_id] = f"{type(exc).__name__}: {exc}"
    finally:
        if owns_client:
            http.close()
    return observations, errors
