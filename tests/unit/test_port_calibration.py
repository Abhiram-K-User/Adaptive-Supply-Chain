"""Live port calibration from long PortWatch history: episode detection, baselines, curves, API."""

from __future__ import annotations

from datetime import date, timedelta

from fastapi.testclient import TestClient

from asci.uskl.forecasting import detect_recovery_episodes
from asci.uskl.timeseries_store import PortObservation, TimeSeriesStore


def _series(entity: str, days: int, base: float, dips: dict[int, list[float]] | None = None) -> list[PortObservation]:
    """Flat `base` calls/day with optional dips: {start_index: [calls, calls, ...]}."""
    start = date(2023, 1, 1)
    calls = [base] * days
    for at, values in (dips or {}).items():
        calls[at : at + len(values)] = values
    return [PortObservation(entity, (start + timedelta(days=i)).isoformat(), c, None, "TEST") for i, c in enumerate(calls)]


_DIP = [0.5] * 10 + [2, 3, 4, 5]  # ten days near-closed, then recovery


def test_detector_finds_sustained_drop_and_ignores_single_day_noise():
    noisy = _series("PORT_CHENNAI", 200, 6.0, {60: [0.0], 120: [1.0]})  # isolated one-day dips
    assert detect_recovery_episodes(noisy) == []
    dipped = _series("PORT_CHENNAI", 200, 6.0, {100: _DIP})
    episodes = detect_recovery_episodes(dipped)
    assert len(episodes) == 1
    curve = episodes[0]["curve"]
    assert min(curve) < 0.6 and curve[-1] > min(curve)  # drops, then recovers


def test_calibration_replaces_seeds_only_with_enough_episodes():
    store = TimeSeriesStore()
    try:
        prior = store.get_recovery_curve("PORT_KATTUPALLI", "HAZARD_PORT")
        history = (
            _series("PORT_CHENNAI", 400, 6.0, {60: _DIP, 160: _DIP, 260: _DIP})  # 3 measured episodes
            + _series("PORT_KATTUPALLI", 400, 1.2)  # too sparse to measure
        )
        summary = store.calibrate_from_history(history)
        assert summary["ports"]["PORT_CHENNAI"]["episodes"] == 3
        assert summary["ports"]["PORT_CHENNAI"]["curve_source"] == "portwatch_history_episodes"
        assert store.get_baseline_record("PORT_CHENNAI")["daily_vessel_calls"] > 5.0
        assert len(store.get_recovery_curve("PORT_CHENNAI", "HAZARD_PORT")) == 14
        assert summary["ports"]["PORT_KATTUPALLI"]["curve_source"] == "prior_insufficient_episodes"
        assert store.get_recovery_curve("PORT_KATTUPALLI", "HAZARD_PORT") == prior
        dist = store.get_empirical_recovery_distribution("PORT_CHENNAI", "HAZARD_PORT")
        assert dist["source"] == "portwatch_history_episodes" and len(dist["episodes"]) == 3
    finally:
        store._conn.close()


def test_history_does_not_overwrite_newer_rows():
    store = TimeSeriesStore()
    try:
        store.ingest_observations([PortObservation("PORT_CHENNAI", "2023-01-05", 9.0, None, "IMF_PORTWATCH_LIVE_VESSEL_CALLS_ONLY")])
        store.calibrate_from_history(_series("PORT_CHENNAI", 30, 6.0))
        row = {o.obs_date: o for o in store.query_recent_series("PORT_CHENNAI", 60)}["2023-01-05"]
        assert row.vessel_calls == 9.0 and row.source == "IMF_PORTWATCH_LIVE_VESSEL_CALLS_ONLY"
    finally:
        store._conn.close()


def test_calibration_api(monkeypatch):
    from asci.api.main import create_app

    api_client = TestClient(create_app())
    history = _series("PORT_CHENNAI", 400, 6.0, {60: _DIP, 160: _DIP, 260: _DIP})
    monkeypatch.setattr(
        "asci.ingestion.portwatch_history.fetch_portwatch_history", lambda registry, **_: (history, {})
    )
    res = api_client.post("/ports/calibrate").json()
    assert res["status"] == "calibrated" and res["ports"]["PORT_CHENNAI"]["episodes"] == 3
    status = api_client.get("/ports/calibration").json()
    assert any(p["entity_id"] == "PORT_CHENNAI" and p["episode_count"] == 3 for p in status["ports"])
