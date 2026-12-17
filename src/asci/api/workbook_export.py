"""Multi-sheet styled Excel (.xlsx) workbook export for ASCI Control Tower."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from io import BytesIO
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from asci.core.registry import CanonicalEntityRegistry
from asci.core.state import DisruptionEvent, MitigationPlan, PipelineState

_OLIVE_HEADER = PatternFill(start_color="56661A", end_color="56661A", fill_type="solid")
_SUBHEADER_FILL = PatternFill(start_color="EFECE2", end_color="EFECE2", fill_type="solid")
_ZEBRA_FILL = PatternFill(start_color="FAF8F3", end_color="FAF8F3", fill_type="solid")
_TOTAL_FILL = PatternFill(start_color="E5ECD2", end_color="E5ECD2", fill_type="solid")

_HEADER_FONT = Font(name="Calibri", size=10, bold=True, color="FFFFFF")
_SECTION_FONT = Font(name="Calibri", size=11, bold=True, color="23261D")
_BODY_FONT = Font(name="Calibri", size=10, color="1E2018")
_BOLD_FONT = Font(name="Calibri", size=10, bold=True, color="1E2018")

_THIN_SIDE = Side(style="thin", color="D8D2C5")
_BORDER = Border(left=_THIN_SIDE, right=_THIN_SIDE, top=_THIN_SIDE, bottom=_THIN_SIDE)


def _str_val(val: Any) -> str:
    return str(getattr(val, "value", val))


def _entity_name(registry: CanonicalEntityRegistry, entity_id: str) -> str:
    if registry.validate_id(entity_id):
        return registry.get(entity_id).name
    return entity_id


def _style_header_row(ws: Any, row_idx: int, col_count: int) -> None:
    for col in range(1, col_count + 1):
        cell = ws.cell(row=row_idx, column=col)
        cell.fill = _OLIVE_HEADER
        cell.font = _HEADER_FONT
        cell.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
        cell.border = _BORDER
    ws.row_dimensions[row_idx].height = 22


def _style_section_banner(ws: Any, row_idx: int, title: str, col_count: int) -> None:
    ws.cell(row=row_idx, column=1, value=title)
    for col in range(1, col_count + 1):
        cell = ws.cell(row=row_idx, column=col)
        cell.fill = _SUBHEADER_FILL
        cell.font = _SECTION_FONT
        cell.border = _BORDER
    ws.row_dimensions[row_idx].height = 20


def _auto_fit_columns(ws: Any, min_w: int = 12, max_w: int = 52) -> None:
    for col_idx in range(1, ws.max_column + 1):
        max_len = 0
        for row in ws.iter_rows(min_col=col_idx, max_col=col_idx, values_only=True):
            val = row[0]
            if val is None:
                continue
            text = str(val)
            longest_line = max((len(line) for line in text.splitlines()), default=0)
            if longest_line > max_len:
                max_len = longest_line
        ws.column_dimensions[get_column_letter(col_idx)].width = max(min_w, min(max_w, max_len + 4))


def _style_data_rows(ws: Any, start_row: int, end_row: int, col_count: int) -> None:
    for r in range(start_row, end_row + 1):
        zebra = (r - start_row) % 2 == 1
        for c in range(1, col_count + 1):
            cell = ws.cell(row=r, column=c)
            if cell.font == Font():  # default
                cell.font = _BODY_FONT
            cell.border = _BORDER
            cell.alignment = Alignment(vertical="top", wrap_text=True)
            if zebra and cell.fill.fill_type is None:
                cell.fill = _ZEBRA_FILL


def build_audit_workbook_bytes(
    *,
    registry: CanonicalEntityRegistry,
    events: list[DisruptionEvent],
    decisions: list[dict[str, Any]],
    live_telemetry: dict[str, Any],
    network_scale: str,
    plan_state: PipelineState | None = None,
    fallback_plan: MitigationPlan | None = None,
) -> bytes:
    """Build a 6-sheet Excel workbook capturing allocations, disruptions, decisions, risk, and traces."""
    wb = Workbook()
    plan = (plan_state.candidate_plan if plan_state else None) or fallback_plan
    verif = plan_state.verification_report if plan_state else None
    dash = plan_state.dashboard_payload if plan_state else None
    active_event = plan_state.event if plan_state else None
    fx_rate = float(live_telemetry.get("live_usd_inr") or 84.5)

    # ------------------------------------------------------------------
    # Sheet 1: Executive Summary
    # ------------------------------------------------------------------
    ws1 = wb.active
    ws1.title = "Executive Summary"
    ws1.append(["Section / Metric", "Value", "Context / Details"])
    _style_header_row(ws1, 1, 3)
    ws1.freeze_panes = "A2"

    summary_rows: list[tuple[str, Any, str]] = [
        ("Exported At (UTC)", datetime.now(UTC).isoformat(), "ASCI Control Tower multi-sheet audit workbook"),
        ("Network Scale", network_scale, f"{len(registry.all_entities())} canonical corridor entities"),
        ("Live FX Rate (USD/INR)", fx_rate, f"{live_telemetry.get('fx_source', 'seed')} ({live_telemetry.get('fx_date', 'N/A')})"),
        (
            "Traffic & Weather Mode",
            str(live_telemetry.get("traffic_provider", "weather_coupled_osrm")),
            f"{live_telemetry.get('traffic_adjusted_edges', 0)} traffic links · {live_telemetry.get('weather_adjusted_edges', 0)} weather links",
        ),
        ("Disruptions Tracked", len(events), f"{sum(1 for e in events if _str_val(e.status) in ('NEW', 'UPDATED'))} active / {sum(1 for e in events if _str_val(e.status) == 'MITIGATED')} mitigated"),
        ("Planner Decisions Recorded", len(decisions), "Loop L2 decision memory audit log"),
    ]

    if active_event:
        summary_rows.extend([
            ("Active Planned Event", active_event.event_id, active_event.raw_headline),
            ("Event Epicenter", f"{_entity_name(registry, active_event.primary_entity_id)} ({active_event.primary_entity_id})", f"Severity {round(active_event.severity * 100)}% · {active_event.estimated_duration_days}d"),
        ])

    if plan:
        rail_pct = round(float(plan.mode_split.get("INTERMODAL_RAIL", 0.0)) * 100.0, 1)
        road_pct = round(float(plan.mode_split.get("ROAD", 0.0)) * 100.0, 1)
        summary_rows.extend([
            ("Plan ID / Session ID", plan.plan_id, plan_state.session_id if plan_state else "persisted_plan"),
            ("Solver Engine", plan.solver_engine, f"Risk formulation: {plan.risk_mode}"),
            ("Objective Cost (USD)", round(plan.objective_cost, 2), f"Estimated INR: ₹{round(plan.objective_cost * fx_rate, 2):,.2f}"),
            ("CVaR Tail Cost (USD)", round(plan.cvar_cost, 2) if plan.cvar_cost is not None else "N/A", "95%-quantile scenario CVaR"),
            ("Unmet Demand (TEU/d)", round(plan.unmet_demand_teu, 2), f"{len(plan.allocations)} active route allocations"),
            ("Mode Split", f"{rail_pct}% Rail / {road_pct}% Road", plan.summary),
        ])

    if verif:
        all_chk = verif.l1_checks + verif.l2_checks + verif.l3_checks
        passed_cnt = sum(1 for c in all_chk if _str_val(c.verdict) == "PASS")
        summary_rows.append(("L1-L3 Verification", _str_val(verif.overall_verdict), f"{passed_cnt}/{len(all_chk)} checks passed"))

    briefing = dash.executive_briefing if dash else {}
    if isinstance(briefing, dict) and briefing:
        summary_rows.extend([
            ("AI Briefing Provider", f"{briefing.get('mode', 'deterministic')} ({briefing.get('provider', 'local')})", str(briefing.get("headline", ""))),
            ("DeBERTa NLI Grounding", str(briefing.get("entailment_backend", "checked")), f"Claim support: {round(float(briefing.get('claim_support_rate', 1.0)) * 100, 1)}%"),
            ("Executive Summary", str(briefing.get("executive_summary", "")), " | ".join(briefing.get("cited_ids", []))),
            ("Key Mitigating Actions", " ; ".join(briefing.get("key_actions", [])), ""),
            ("Line-Stop Watchouts", " ; ".join(briefing.get("line_stop_watchouts", [])), ""),
        ])

    for idx, row in enumerate(summary_rows, start=2):
        ws1.append(list(row))
        ws1.cell(row=idx, column=1).font = _BOLD_FONT
    _style_data_rows(ws1, 2, ws1.max_row, 3)
    _auto_fit_columns(ws1, max_w=64)

    # ------------------------------------------------------------------
    # Sheet 2: Route Allocations
    # ------------------------------------------------------------------
    ws2 = wb.create_sheet("Route Allocations")
    alloc_headers = [
        "Origin ID",
        "Origin Name",
        "Destination ID",
        "Destination Name",
        "Full Route Path",
        "Commodity",
        "Mode",
        "Flow (TEU/d)",
        "Unit Cost (USD)",
        "Total Cost (USD)",
        "Total Cost (INR)",
    ]
    ws2.append(alloc_headers)
    _style_header_row(ws2, 1, len(alloc_headers))
    ws2.freeze_panes = "A2"

    total_teu = 0.0
    total_usd = 0.0
    total_inr = 0.0
    if plan and plan.allocations:
        for alloc in sorted(plan.allocations, key=lambda a: a.flow_teu, reverse=True):
            mode_str = getattr(alloc.mode, "value", str(alloc.mode))
            path_names = " -> ".join(_entity_name(registry, nid) for nid in alloc.path)
            cost_inr = round(alloc.total_cost * fx_rate, 2)
            total_teu += alloc.flow_teu
            total_usd += alloc.total_cost
            total_inr += cost_inr
            ws2.append([
                alloc.origin_id,
                _entity_name(registry, alloc.origin_id),
                alloc.destination_id,
                _entity_name(registry, alloc.destination_id),
                path_names,
                alloc.commodity,
                mode_str,
                round(alloc.flow_teu, 2),
                round(alloc.unit_cost, 2),
                round(alloc.total_cost, 2),
                cost_inr,
            ])
        tot_row = ws2.max_row + 1
        ws2.append([
            "TOTAL",
            f"{len(plan.allocations)} routes",
            "",
            "",
            "",
            "",
            "",
            round(total_teu, 2),
            "",
            round(total_usd, 2),
            round(total_inr, 2),
        ])
        for c in range(1, len(alloc_headers) + 1):
            cell = ws2.cell(row=tot_row, column=c)
            cell.fill = _TOTAL_FILL
            cell.font = _BOLD_FONT
            cell.border = _BORDER
        _style_data_rows(ws2, 2, tot_row - 1, len(alloc_headers))
        for r in range(2, tot_row + 1):
            ws2.cell(row=r, column=8).number_format = "#,##0.00"
            ws2.cell(row=r, column=9).number_format = "$#,##0.00"
            ws2.cell(row=r, column=10).number_format = "$#,##0.00"
            ws2.cell(row=r, column=11).number_format = "₹#,##0.00"
    else:
        ws2.append(["No active plan allocations available. Run an optimization first."])
    _auto_fit_columns(ws2)

    # ------------------------------------------------------------------
    # Sheet 3: Disruptions Log
    # ------------------------------------------------------------------
    ws3 = wb.create_sheet("Disruptions Log")
    dis_headers = [
        "Event ID",
        "Status",
        "Type",
        "Primary Entity ID",
        "Primary Entity Name",
        "Affected Entities",
        "Severity (%)",
        "Confidence (%)",
        "Duration (d)",
        "Corroborations",
        "Source Feed",
        "Timestamp",
        "Headline",
    ]
    ws3.append(dis_headers)
    _style_header_row(ws3, 1, len(dis_headers))
    ws3.freeze_panes = "A2"

    for ev in events:
        ws3.append([
            ev.event_id,
            _str_val(ev.status),
            _str_val(ev.event_type),
            ev.primary_entity_id,
            _entity_name(registry, ev.primary_entity_id),
            ", ".join(ev.affected_entity_ids),
            round(ev.severity * 100.0, 1),
            round(ev.confidence * 100.0, 1),
            round(ev.estimated_duration_days, 1),
            ev.corroboration_count,
            ev.source_feed,
            ev.timestamp.isoformat(),
            ev.raw_headline,
        ])
    if ws3.max_row >= 2:
        _style_data_rows(ws3, 2, ws3.max_row, len(dis_headers))
    _auto_fit_columns(ws3)

    # ------------------------------------------------------------------
    # Sheet 4: Decisions Summary
    # ------------------------------------------------------------------
    ws4 = wb.create_sheet("Decisions Summary")
    _style_section_banner(ws4, 1, "Decision Memory Summary (Loop L2)", 8)
    approved = sum(1 for d in decisions if d.get("decision") == "APPROVE")
    edited = sum(1 for d in decisions if d.get("decision") == "EDIT")
    rejected = sum(1 for d in decisions if d.get("decision") == "REJECT")
    ws4.append(["Total Decisions", len(decisions), "Approved", approved, "Edited", edited, "Rejected", rejected])
    for c in range(1, 9):
        cell = ws4.cell(row=2, column=c)
        cell.border = _BORDER
        if c % 2 == 1:
            cell.font = _BOLD_FONT
    ws4.append([])

    dec_headers = ["Decision ID", "Verdict", "Plan ID", "Session ID", "Planner", "Comments", "Overrides JSON", "Timestamp"]
    ws4.append(dec_headers)
    _style_header_row(ws4, 4, len(dec_headers))
    ws4.freeze_panes = "A5"
    for d in decisions:
        mods_raw = d.get("modifications_json") or "{}"
        if isinstance(mods_raw, dict):
            mods_raw = json.dumps(mods_raw)
        ws4.append([
            d.get("decision_id"),
            d.get("decision"),
            d.get("plan_id"),
            d.get("session_id"),
            d.get("planner_id"),
            d.get("comments") or "",
            str(mods_raw),
            str(d.get("timestamp") or ""),
        ])
    if ws4.max_row >= 5:
        _style_data_rows(ws4, 5, ws4.max_row, len(dec_headers))
    _auto_fit_columns(ws4)

    # ------------------------------------------------------------------
    # Sheet 5: Plant Risk & L1-L3 Checks
    # ------------------------------------------------------------------
    ws5 = wb.create_sheet("Plant Risk & L1-L3 Checks")
    _style_section_banner(ws5, 1, "Section A: Plant Time-to-Line-Stop Forecast", 7)
    ttls_headers = ["Plant ID", "Plant Name", "Days of Cover", "Expected Delay (d)", "Time-to-Line-Stop (d)", "Line-Stop Risk (%)", "Critical"]
    ws5.append(ttls_headers)
    _style_header_row(ws5, 2, len(ttls_headers))
    ttls_rows = dash.line_stop_forecast if dash else []
    for row in ttls_rows:
        ws5.append([
            row.get("plant_id"),
            row.get("plant_name") or _entity_name(registry, str(row.get("plant_id", ""))),
            row.get("days_of_cover"),
            row.get("expected_delay_days"),
            row.get("time_to_line_stop_days"),
            round(float(row.get("line_stop_risk", 0.0)) * 100.0, 1),
            "YES" if row.get("critical") else "NO",
        ])
    if ws5.max_row >= 3:
        _style_data_rows(ws5, 3, ws5.max_row, len(ttls_headers))

    ws5.append([])
    sec_b_row = ws5.max_row + 1
    _style_section_banner(ws5, sec_b_row, "Section B: L1-L3 Mathematical & Citation Verification Checks", 7)
    chk_header_row = sec_b_row + 1
    ws5.append(["Layer", "Check Name", "Verdict", "Details", "", "", ""])
    _style_header_row(ws5, chk_header_row, 4)
    if verif:
        for chk in verif.l1_checks + verif.l2_checks + verif.l3_checks:
            ws5.append([_str_val(chk.layer), chk.check_name, _str_val(chk.verdict), chk.details])
        _style_data_rows(ws5, chk_header_row + 1, ws5.max_row, 4)
    _auto_fit_columns(ws5)

    # ------------------------------------------------------------------
    # Sheet 6: RAG Trace & Citations
    # ------------------------------------------------------------------
    ws6 = wb.create_sheet("RAG Trace & Citations")
    _style_section_banner(ws6, 1, "Section A: Stage A-E Operator Execution Trace", 6)
    ws6.append(["Step #", "Operator", "Duration (ms)", "Compute Cost", "Output Summary", "Metrics JSON"])
    _style_header_row(ws6, 2, 6)
    if plan_state and plan_state.trace:
        for tr in plan_state.trace:
            ws6.append([
                tr.step_index,
                _str_val(tr.operator_type),
                round(tr.duration_ms, 2),
                round(tr.cost, 5),
                tr.output_summary,
                json.dumps(tr.metrics),
            ])
        _style_data_rows(ws6, 3, ws6.max_row, 6)

    ws6.append([])
    cit_banner = ws6.max_row + 1
    _style_section_banner(ws6, cit_banner, "Section B: Cited Evidence Provenance", 6)
    cit_hdr = cit_banner + 1
    ws6.append(["Citation ID", "Source", "Trust Tier", "Relevance", "Publication Date", "Snippet"])
    _style_header_row(ws6, cit_hdr, 6)
    ev_rows = dash.evidence_provenance if dash else []
    for item in ev_rows:
        ws6.append([
            item.get("citation_id"),
            item.get("source"),
            item.get("trust_tier"),
            item.get("relevance_score"),
            item.get("publication_date"),
            item.get("snippet"),
        ])
    if ev_rows:
        _style_data_rows(ws6, cit_hdr + 1, ws6.max_row, 6)
    _auto_fit_columns(ws6, max_w=64)

    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()
