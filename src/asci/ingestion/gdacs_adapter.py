"""
GDACS Disaster Alert Ingestion Adapter.
Parses GeoJSON cyclone/flood alerts and spatial footprints with local fallback replay.
"""

from __future__ import annotations

import json
import logging
import os
import xml.etree.ElementTree as ET
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any

import httpx

from asci.core.state import DisruptionEventType, RawSignal, TrustTier
from asci.ingestion.base import default_feeds_dir

GDACS_API_URL = "https://www.gdacs.org/gdacsapi/api/events/geteventlist/SEARCH"
GDACS_RSS_URL = "https://www.gdacs.org/xml/rss.xml"


class GDACSAdapter:
    """Adapter for GDACS cyclone and flood hazard alerts."""

    def __init__(
        self,
        fallback_path: str | Path | None = None,
        timeout_sec: float | None = None,
    ) -> None:
        self.fallback_path = (
            Path(fallback_path) if fallback_path else default_feeds_dir() / "gdacs_alerts_sample.json"
        )
        env_timeout = os.environ.get("ASCI_FEED_TIMEOUT_SECONDS")
        self.timeout_sec = (
            timeout_sec
            if timeout_sec is not None
            else (float(env_timeout) if env_timeout else 6.0)
        )
        self.api_url = os.environ.get("ASCI_GDACS_API_URL") or GDACS_API_URL
        self.rss_url = os.environ.get("ASCI_GDACS_RSS_URL") or GDACS_RSS_URL
        self.last_fetch_mode: str = "uninitialized"
        self.last_error: str | None = None
        self.last_fetched_at: str | None = None

    def fetch(self, use_fallback: bool = True, *, allow_fallback: bool = True) -> list[RawSignal]:
        """Fetch alerts from GDACS API or local replay JSON."""
        data: dict[str, Any] | None = None
        self.last_error = None
        if not use_fallback:
            try:
                resp = httpx.get(
                    self.api_url,
                    params={"eventlist": "TC,FL", "country": "India"},
                    headers={"User-Agent": "ASCI-Control-Tower/2.0"},
                    timeout=self.timeout_sec,
                )
                resp.raise_for_status()
                data = resp.json()
                self.last_fetch_mode = "live"
            except (httpx.HTTPError, ValueError) as exc:
                data = None
                self.last_error = f"{type(exc).__name__}: {exc}"
            if data is None:
                # The GDACS JSON API is often unreachable from some networks; the public RSS feed
                # carries the same live alerts, so try it before giving up.
                try:
                    data = self._fetch_rss_as_features()
                    self.last_fetch_mode = "live_rss"
                    self.last_error = None
                except (httpx.HTTPError, ValueError, ET.ParseError) as rss_exc:
                    self.last_error = f"{self.last_error}; RSS {type(rss_exc).__name__}: {rss_exc}"
                    data = None

        if data is None:
            if not use_fallback and not allow_fallback:
                self.last_fetch_mode = "unavailable"
                self.last_fetched_at = datetime.now(UTC).isoformat()
                return []
            self.last_fetch_mode = "fallback"
            if not self.fallback_path.exists():
                return []
            with open(self.fallback_path, encoding="utf-8") as f:
                data = json.load(f)

        self.last_fetched_at = datetime.now(UTC).isoformat()
        return self.parse_feature_collection(data)

    def _fetch_rss_as_features(self) -> dict[str, Any]:
        """Fetch the live GDACS RSS feed and convert India-relevant items to a GeoJSON feature collection."""
        resp = httpx.get(self.rss_url, headers={"User-Agent": "ASCI-Control-Tower/2.0"},
                         timeout=max(self.timeout_sec, 15.0), follow_redirects=True)
        resp.raise_for_status()
        return self.rss_to_feature_collection(resp.text)

    @staticmethod
    def rss_to_feature_collection(xml_text: str) -> dict[str, Any]:
        """Convert GDACS RSS XML into the feature-collection shape returned by the JSON API."""
        ns = {"gdacs": "http://www.gdacs.org", "geo": "http://www.w3.org/2003/01/geo/wgs84_pos#"}
        root = ET.fromstring(xml_text)
        features: list[dict[str, Any]] = []
        for item in root.iter("item"):
            def g(tag: str, _item: ET.Element = item) -> str:
                el = _item.find(tag, ns)
                return (el.text or "").strip() if el is not None and el.text else ""

            event_type = g("gdacs:eventtype").upper()
            alert = g("gdacs:alertlevel") or "Green"
            if event_type not in ("TC", "FL", "EQ") or (event_type == "EQ" and alert.lower() == "green"):
                continue
            try:
                lat, lon = float(g("geo:Point/geo:lat")), float(g("geo:Point/geo:long"))
            except ValueError:
                continue
            iso3 = g("gdacs:iso3").upper()
            in_region = 5.0 <= lat <= 37.5 and 67.0 <= lon <= 98.0
            if "IND" not in iso3 and not (event_type == "TC" and in_region):
                continue
            features.append({
                "type": "Feature",
                "geometry": {"type": "Point", "coordinates": [lon, lat]},
                "properties": {
                    "eventid": f"{event_type}{g('gdacs:eventid')}_{g('gdacs:episodeid')}",
                    "eventtype": event_type,
                    "alertlevel": alert,
                    "name": g("title"),
                    "description": g("description") or g("title"),
                    "fromdate": _rfc822_to_iso(g("gdacs:fromdate")),
                    "todate": _rfc822_to_iso(g("gdacs:todate")),
                    "url": g("link") or None,
                    "country": g("gdacs:country"),
                },
            })
        return {"type": "FeatureCollection", "features": features}

    @staticmethod
    def parse_feature_collection(payload: dict[str, Any]) -> list[RawSignal]:
        """Convert GeoJSON FeatureCollection into untrusted RawSignal containers."""
        if not isinstance(payload, dict) or not isinstance(payload.get("features"), list):
            raise ValueError("GDACS response must be a GeoJSON feature collection")
        signals = []
        for feature in payload["features"]:
            try:
                signals.extend(GDACSAdapter._parse_features_unchecked({"features": [feature]}))
            except (ValueError, TypeError, AttributeError, KeyError, IndexError):
                logging.getLogger(__name__).warning("Skipped malformed GDACS feature")
        return signals

    @staticmethod
    def _parse_features_unchecked(payload: dict[str, Any]) -> list[RawSignal]:
        """Parse a feature, with malformed-record isolation handled by the caller."""
        signals: list[RawSignal] = []
        for feature in payload.get("features", []):
            props = feature.get("properties", {})
            geom = feature.get("geometry", {}) or {}
            geom_type = geom.get("type", "")
            coords = geom.get("coordinates")

            lat: float | None = None
            lon: float | None = None
            polygon: list[tuple[float, float]] = []

            if geom_type == "Point" and isinstance(coords, list) and len(coords) >= 2:
                lon, lat = float(coords[0]), float(coords[1])
            elif geom_type == "Polygon" and isinstance(coords, list) and coords:
                ring = coords[0]
                # GeoJSON ring points are [lon, lat] -> convert to (lat, lon)
                polygon = [(float(pt[1]), float(pt[0])) for pt in ring if len(pt) >= 2]
                if polygon:
                    lat = round(sum(p[0] for p in polygon) / len(polygon), 5)
                    lon = round(sum(p[1] for p in polygon) / len(polygon), 5)
            elif geom_type == "MultiPolygon" and isinstance(coords, list) and coords:
                first_poly = coords[0]
                if isinstance(first_poly, list) and first_poly:
                    ring = first_poly[0]
                    polygon = [(float(pt[1]), float(pt[0])) for pt in ring if len(pt) >= 2]
                    if polygon:
                        lat = round(sum(p[0] for p in polygon) / len(polygon), 5)
                        lon = round(sum(p[1] for p in polygon) / len(polygon), 5)

            event_id = str(props.get("eventid", "GDACS_UNKNOWN"))
            event_code = str(props.get("eventtype", "TC")).upper()
            alert_level = str(props.get("alertlevel", "Orange")).lower()

            sev_data = props.get("severitydata")
            raw_sev = sev_data.get("severity") if isinstance(sev_data, dict) else None
            if isinstance(raw_sev, (int, float)) and 0.0 <= float(raw_sev) <= 1.0:
                severity = float(raw_sev)
            else:
                severity = {"red": 0.88, "orange": 0.65, "green": 0.35}.get(alert_level, 0.6)

            from_str = props.get("fromdate")
            to_str = props.get("todate")
            published_at = _parse_iso(from_str) or datetime.now(UTC)
            to_dt = _parse_iso(to_str)
            duration_days = 3.0
            if to_dt and to_dt > published_at:
                duration_days = max(1.0, round((to_dt - published_at).total_seconds() / 86400.0, 1))

            hint_type = (
                DisruptionEventType.HAZARD_PORT
                if event_code == "TC"
                else DisruptionEventType.HAZARD_ROAD
            )

            name = str(props.get("name", "GDACS Hazard Alert"))
            desc = str(props.get("description", name))
            headline = f"GDACS {alert_level.upper()} Alert: {name}"
            source_url = _extract_url(props.get("url"))

            signals.append(
                RawSignal(
                    signal_id=f"SIG_{event_id}",
                    source_feed="GDACS",
                    trust_tier=TrustTier.TIER_A,
                    raw_headline=headline,
                    raw_text=desc,
                    published_at=published_at,
                    latitude=lat,
                    longitude=lon,
                    polygon=polygon,
                    source_url=source_url,
                    hint_event_type=hint_type,
                    hint_severity=severity,
                    hint_duration_days=duration_days,
                    metadata={"alertlevel": alert_level, "gdacs_eventtype": event_code,
                              "publication_time_inferred": _parse_iso(from_str) is None},
                )
            )
        return signals


def _extract_url(raw_url: Any) -> str | None:
    """Safely extract string URL from GDACS properties.url (which can be a str or dict)."""
    if isinstance(raw_url, str) and raw_url.strip():
        return raw_url.strip()
    if isinstance(raw_url, dict):
        for key in ("report", "details", "geometry"):
            val = raw_url.get(key)
            if isinstance(val, str) and val.strip():
                return val.strip()
        for val in raw_url.values():
            if isinstance(val, str) and val.strip():
                return val.strip()
    return None


def _rfc822_to_iso(val: str) -> str | None:
    if not val:
        return None
    try:
        dt = parsedate_to_datetime(val)
    except (TypeError, ValueError):
        return None
    return (dt if dt.tzinfo else dt.replace(tzinfo=UTC)).isoformat()


def _parse_iso(val: Any) -> datetime | None:
    if not isinstance(val, str) or not val.strip():
        return None
    try:
        dt = datetime.fromisoformat(val.strip().replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=UTC)
    except ValueError:
        return None

