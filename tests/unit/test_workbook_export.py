"""Unit tests for the 6-sheet Excel (.xlsx) workbook export endpoint."""

from __future__ import annotations

from io import BytesIO
from pathlib import Path

from fastapi.testclient import TestClient
from openpyxl import load_workbook

from asci.api.main import create_app


def test_export_workbook_contains_all_six_populated_sheets(tmp_path: Path) -> None:
    app = create_app(network_scale="v0_core", data_dir=tmp_path)
    client = TestClient(app)

    ingest = client.post(
        "/events",
        json={
            "source_feed": "TEST_WB",
            "trust_tier": "TIER_A",
            "raw_headline": "Kamarajar Port cyclone berth closure test",
            "raw_text": "Cyclone swell halted berth operations at Kamarajar Port for 3 days.",
            "primary_entity_id": "PORT_KAMARAJAR",
            "event_type": "HAZARD_PORT",
            "severity": 0.85,
            "estimated_duration_days": 3.0,
            "enable_llm": False,
        },
    )
    assert ingest.status_code == 201
    event_id = ingest.json()["event_id"]

    plan_resp = client.post(
        f"/events/{event_id}/plan",
        json={
            "propagation_tier": 3,
            "scenario_sampling_mode": "monte_carlo",
            "scenario_count": 7,
            "controller_mode": "learned_mlp",
            "enable_llm": False,
        },
    )
    assert plan_resp.status_code == 200
    body = plan_resp.json()
    plan_id = body["plan"]["plan_id"]
    session_id = body["session_id"]

    dec_resp = client.post(
        "/decisions",
        json={
            "plan_id": plan_id,
            "session_id": session_id,
            "decision": "APPROVE",
            "planner_id": "wb_tester",
            "comments": "Workbook test approval",
            "modifications": {},
        },
    )
    assert dec_resp.status_code == 201

    wb_resp = client.get(f"/export/workbook?plan_id={plan_id}&session_id={session_id}")
    assert wb_resp.status_code == 200
    assert (
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        in wb_resp.headers.get("content-type", "")
    )
    assert ".xlsx" in wb_resp.headers.get("content-disposition", "")

    wb = load_workbook(BytesIO(wb_resp.content))
    assert wb.sheetnames == [
        "Executive Summary",
        "Route Allocations",
        "Disruptions Log",
        "Decisions Summary",
        "Plant Risk & L1-L3 Checks",
        "RAG Trace & Citations",
    ]

    assert wb["Executive Summary"].max_row >= 10
    assert wb["Route Allocations"].max_row >= 3
    disruptions_text = "\n".join(
        str(cell)
        for row in wb["Disruptions Log"].iter_rows(values_only=True)
        for cell in row
        if cell is not None
    )
    assert "Kamarajar Port cyclone berth closure test" in disruptions_text

    decisions_text = "\n".join(
        str(cell)
        for row in wb["Decisions Summary"].iter_rows(values_only=True)
        for cell in row
        if cell is not None
    )
    assert "APPROVE" in decisions_text
    assert "wb_tester" in decisions_text

    assert wb["Plant Risk & L1-L3 Checks"].max_row >= 6
    assert wb["RAG Trace & Citations"].max_row >= 6
