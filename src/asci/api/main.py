"""
FastAPI REST Application for Adaptive Supply Chain Intelligence Platform.
Endpoints for event ingestion, live/replay feed polling, planning, human decisions,
evidence search, network topology, and canonical registry queries.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import random
import threading
import uuid
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import FastAPI, HTTPException, Query, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from asci.api.evaluations import evaluation_router
from asci.api.workbook_export import build_audit_workbook_bytes
from asci.core.contracts import PipelineConfig
from asci.core.registry import EntityType, get_canonical_registry
from asci.core.state import (
    DashboardPayload,
    DisruptionEvent,
    DisruptionEventType,
    EventStatus,
    EvidenceItem,
    MitigationPlan,
    PipelineState,
    PipelineStatus,
    RawSignal,
    TrustTier,
    VerificationReport,
)
from asci.ingestion import (
    GDACSAdapter,
    GDELTRSSAdapter,
    IMDWeatherAdapter,
    PortWatchAnomalyDetector,
)
from asci.ingestion.live_telemetry import LiveCorridorTelemetry
from asci.llm import (
    LLMExtractorBackend,
    MultiProviderLLMClient,
    PlanBriefingGenerator,
    load_local_dotenv,
)
from asci.llm.copilot import GroundedCorridorCopilot
from asci.stages import (
    StageAEventPerception,
    StageBCorridorRisk,
    StageCController,
    StageDOptimiserAndVerifier,
    StageEDashboard,
    WalkingSkeletonPipeline,
)
from asci.stages.vulnerability import run_n1_vulnerability_sweep
from asci.uskl.decision_store import DecisionTraceStore
from asci.uskl.event_store import SQLiteEventStore
from asci.uskl.graph_store import CorridorGraphStore
from asci.uskl.timeseries_store import TimeSeriesStore
from asci.uskl.vector_store import SemanticVectorStore
from asci.utils.net import use_system_trust_store

# ---------------------------------------------------------------------------
# Request & Response Schemas
# ---------------------------------------------------------------------------


class IngestEventRequest(BaseModel):
    """Payload for submitting a disruption alert."""

    raw_headline: str
    raw_text: str
    source_feed: str = "MANUAL_OPERATIONAL_ALERT"
    trust_tier: TrustTier = TrustTier.TIER_B
    primary_entity_id: str | None = None
    affected_entity_ids: list[str] = Field(default_factory=list)
    event_type: DisruptionEventType | None = None
    severity: float | None = Field(default=None, ge=0.0, le=1.0)
    estimated_duration_days: float | None = Field(default=None, gt=0.0)
    latitude: float | None = None
    longitude: float | None = None
    enable_llm: bool = False
    llm_provider: Literal["auto", "groq", "gemini", "openai", "ollama", "deterministic"] | None = None


class IngestEventResponse(BaseModel):
    event_id: str
    primary_entity_id: str
    affected_entity_ids: list[str]
    event_type: DisruptionEventType
    severity: float
    confidence: float
    corroboration_count: int
    status: EventStatus


class ReplayIngestResponse(BaseModel):
    signals_collected: int
    events_persisted: int
    events: list[IngestEventResponse]
    mode: str = "replay"
    source_statuses: list[dict[str, Any]] = Field(default_factory=list)
    weather_telemetry: list[dict[str, Any]] = Field(default_factory=list)


class GeneratePlanRequest(BaseModel):
    """Configuration overrides for pipeline execution."""

    lambda_cost_budget: float = Field(default=0.05, ge=0.0)
    session_id: str | None = Field(default=None, pattern=r"^SESS_[A-Za-z0-9_-]{8,64}$")
    random_seed: int = Field(default=42)
    k_hop_neighborhood: int = Field(default=2, ge=1, le=4)
    risk_mode: Literal["DETERMINISTIC", "EXPECTED_COST", "CVAR"] = Field(default="EXPECTED_COST")
    cvar_alpha: float = Field(default=0.90, ge=0.5, lt=1.0)
    solver_type: Literal["OR_TOOLS", "NETWORKX"] = Field(default="OR_TOOLS")
    propagation_tier: Literal[1, 2, 3] = Field(default=2)
    enable_llm: bool = Field(default=False)
    llm_provider: Literal["auto", "groq", "gemini", "openai", "ollama", "deterministic"] | None = None
    controller_mode: Literal["rule_router", "learned_mlp", "always_full", "fixed_rag", "no_rag"] = Field(
        default="rule_router"
    )
    scenario_sampling_mode: Literal["discrete_3", "monte_carlo"] = Field(default="monte_carlo")
    scenario_count: int = Field(default=15, ge=3, le=30)


class PlanResponse(BaseModel):
    session_id: str
    event_id: str
    status: PipelineStatus
    plan: MitigationPlan | None
    verification: VerificationReport | None
    dashboard: DashboardPayload | None
    compute_cost: float
    step_count: int


class RecordDecisionRequest(BaseModel):
    """Human planner feedback payload (Loop L2 Decision Memory)."""

    plan_id: str
    session_id: str
    decision: Literal["APPROVE", "EDIT", "REJECT"]
    planner_id: str = Field(min_length=1)
    comments: str = ""
    modifications: dict[str, Any] = Field(default_factory=dict)


class RecordDecisionResponse(BaseModel):
    decision_id: int
    plan_id: str
    session_id: str
    decision: str
    planner_id: str
    indexed_citation_id: str | None = None
    event_status: str | None = None


class MitigateEventRequest(BaseModel):
    """Apply an optimized mitigation plan to resolve/mitigate an active disruption."""

    plan_id: str | None = None
    session_id: str | None = None
    planner_id: str = Field(default="control_tower_operator", min_length=1)
    comments: str = ""


class MitigateEventResponse(BaseModel):
    event: DisruptionEvent
    plan_id: str | None = None
    decision_id: int | None = None
    indexed_citation_id: str | None = None


class WhatIfRequest(BaseModel):
    """Payload for interactive What-If sensitivity scenario (PRD 10.2)."""

    event_id: str | None = None
    target_entity_id: str
    capacity_multiplier: float = Field(default=0.35, ge=0.0, le=1.0)
    duration_days: float = Field(default=4.0, gt=0.0, le=30.0)
    risk_mode: Literal["DETERMINISTIC", "EXPECTED_COST", "CVAR"] = "CVAR"
    propagation_tier: Literal[1, 2, 3] = 2
    baseline_plan_id: str | None = None


class WhatIfResponse(BaseModel):
    """Side-by-side sensitivity delta response against active baseline."""

    simulated_plan: MitigationPlan | None
    verification: VerificationReport | None
    cost_delta: float
    unmet_demand_delta_teu: float
    rail_share_delta_pct: float
    baseline_total_cost: float
    simulated_total_cost: float


class ParetoFrontierRequest(BaseModel):
    """Request payload for multi-objective Cost vs. Carbon vs. Risk Pareto optimization."""

    event_id: str | None = None
    risk_mode: Literal["DETERMINISTIC", "EXPECTED_COST", "CVAR"] = "CVAR"
    propagation_tier: Literal[1, 2, 3] = 2
    carbon_prices: list[float] | None = Field(default=None, min_length=2, max_length=10)


class CopilotAskRequest(BaseModel):
    """Natural-language query for the DeBERTa-v3 NLI-verified Corridor Copilot."""

    question: str = Field(min_length=2, max_length=600)
    enable_llm: bool = True
    llm_provider: Literal["auto", "groq", "gemini", "openai", "ollama", "deterministic"] | None = None
    plan_id: str | None = None


def create_app(
    data_dir: str | Path | None = None,
    network_scale: str | None = None,
    llm_client: MultiProviderLLMClient | None = None,
) -> FastAPI:
    """
    Create configured FastAPI app.
    Uses file-backed SQLite + JSONL persistence when `data_dir` (or env `ASCI_DATA_DIR`)
    is provided; falls back to in-memory stores for ephemeral testing.
    """
    use_system_trust_store()
    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        try:
            yield
        finally:
            for store in (event_store, decision_store, timeseries_store):
                store._conn.close()

    api = FastAPI(
        title="Adaptive Supply Chain Intelligence Platform API",
        description="Agentic-RAG Decision Support for India's automotive logistics network",
        version="2.0.0",
        lifespan=lifespan,
    )
    api.add_middleware(
        CORSMiddleware,
        # Comma-separated allow-list, e.g. "http://localhost:5173". Default "*" keeps prior behaviour; the
        # built UI is same-origin and needs no CORS, so restrict this in any shared deployment.
        allow_origins=[o.strip() for o in os.environ.get("ASCI_CORS_ORIGINS", "*").split(",") if o.strip()],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    # Optional shared key for state-changing requests. Off unless ASCI_API_KEY is set, so local use is
    # unchanged. This is a deployment gate, not per-user authentication (put SSO in front for that).
    required_api_key = os.environ.get("ASCI_API_KEY", "").strip()
    if required_api_key:
        @api.middleware("http")
        async def require_api_key(request: Request, call_next):
            if request.method not in ("GET", "HEAD", "OPTIONS") and not hmac.compare_digest(
                request.headers.get("x-api-key", ""), required_api_key
            ):
                return JSONResponse(status_code=401, content={"detail": "Missing or invalid X-API-Key header."})
            return await call_next(request)

    api.include_router(evaluation_router(Path(os.environ.get("ASCI_EVALUATION_DIR", "local_data/review/ablations"))))

    resolved_scale = network_scale or os.environ.get("ASCI_NETWORK_SCALE", "v0_core")
    if resolved_scale not in ("v0_core", "v1_corridor", "v2_india"):
        resolved_scale = "v0_core"

    if data_dir is not None and str(data_dir).strip():
        base_dir = Path(data_dir)
        base_dir.mkdir(parents=True, exist_ok=True)
        event_db: str | Path = base_dir / "events.db"
        ts_db: str | Path = base_dir / "timeseries.db"
        decision_db: str | Path = base_dir / "decisions.db"
        trace_jsonl: str | Path | None = base_dir / "traces.jsonl"
    else:
        event_db = ":memory:"
        ts_db = ":memory:"
        decision_db = ":memory:"
        trace_jsonl = None

    active_llm_client = llm_client or MultiProviderLLMClient()
    registry = get_canonical_registry(network_scale=resolved_scale)
    event_store = SQLiteEventStore(db_path=event_db, registry=registry)
    decision_store = DecisionTraceStore(db_path=decision_db, jsonl_trace_path=trace_jsonl)
    graph_store = CorridorGraphStore.load_from_json(registry=registry, network_scale=resolved_scale)
    vector_persist_dir = (
        base_dir / f"vector_index_{resolved_scale}"
        if (data_dir is not None and str(data_dir).strip())
        else None
    )
    # The bundled playbook corpus is authored benchmark material for the South India graphs. The
    # national network starts with no evidence and indexes only real ingested reports and
    # operator-approved decisions.
    vector_store = SemanticVectorStore(
        registry=registry,
        load_default_corpus=resolved_scale != "v2_india",
        persist_dir=vector_persist_dir,
    )
    timeseries_store = TimeSeriesStore(db_path=ts_db, registry=registry)

    stage_a = StageAEventPerception(registry=registry)
    stage_b = StageBCorridorRisk(graph_store=graph_store, registry=registry)
    stage_c = StageCController(
        vector_store=vector_store,
        timeseries_store=timeseries_store,
        registry=registry,
        decision_store=decision_store,
        llm_client=active_llm_client,
    )
    stage_d = StageDOptimiserAndVerifier(
        registry=registry,
        graph_store=graph_store,
        decision_store=decision_store,
    )
    briefing_gen = PlanBriefingGenerator(llm_client=active_llm_client, registry=registry)
    copilot = GroundedCorridorCopilot(
        registry=registry,
        graph_store=graph_store,
        event_store=event_store,
        vector_store=vector_store,
        timeseries_store=timeseries_store,
        llm_client=active_llm_client,
        entailment_verifier=briefing_gen.entailment_verifier,
    )
    vulnerability_cache: dict[tuple[float, float], dict[str, Any]] = {}
    stage_e = StageEDashboard(
        registry=registry,
        graph_store=graph_store,
        briefing_generator=briefing_gen,
    )
    pipeline = WalkingSkeletonPipeline(
        stage_a=stage_a,
        stage_b=stage_b,
        stage_c=stage_c,
        stage_d=stage_d,
        stage_e=stage_e,
    )

    live_telemetry = LiveCorridorTelemetry(network_scale=resolved_scale)
    if resolved_scale == "v2_india":
        live_telemetry.refresh_fx()
        live_telemetry.apply_to_graph_store(graph_store, enable_traffic=False)

    state_cache: dict[str, PipelineState] = {}
    # Live telemetry rewrites graph edge costs/capacities in place; solving while that happens reads a
    # half-updated graph. Serialise graph mutation and pipeline runs (FastAPI runs sync routes in threads).
    graph_lock = threading.RLock()
    feed_status_cache: dict[str, Any] = {
        "live_feeds_enabled": os.environ.get("ASCI_LIVE_FEEDS_ENABLED", "true").strip().lower()
        not in ("0", "false", "no"),
        "poll_interval_seconds": int(
            os.environ.get("ASCI_LIVE_POLL_INTERVAL_SECONDS", "0") or "0"
        ),
        "last_polled_at": None,
        "last_mode": "unpolled",
        "source_statuses": [],
        "weather_telemetry": [],
        "live_telemetry": live_telemetry.summary(),
    }
    repo_root = Path(__file__).resolve().parents[3]
    react_dist_dir = repo_root / "frontend" / "dist"
    react_index_path = react_dist_dir / "index.html"
    react_assets_dir = react_dist_dir / "assets"
    ui_html_path = Path(__file__).resolve().parent.parent / "ui" / "dashboard.html"

    if react_assets_dir.is_dir():
        api.mount("/assets", StaticFiles(directory=str(react_assets_dir)), name="frontend_assets")

    @api.get("/", response_class=HTMLResponse, include_in_schema=False)
    def serve_dashboard() -> HTMLResponse:
        """Serve the built React + TypeScript + Cytoscape.js dashboard (or fallback HTML)."""
        if react_index_path.is_file():
            return HTMLResponse(content=react_index_path.read_text(encoding="utf-8"))
        if not ui_html_path.exists():
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Dashboard UI asset not found.",
            )
        return HTMLResponse(content=ui_html_path.read_text(encoding="utf-8"))

    @api.get("/llm/status", tags=["System"])
    def get_llm_status(provider: str | None = None) -> dict[str, Any]:
        """Return active LLM provider readiness without exposing secrets."""
        return active_llm_client.get_status(provider_override=provider)

    @api.get("/health", tags=["System"])
    def health_check() -> dict[str, str]:
        """Health check endpoint confirming API status and corridor scope."""
        return {
            "status": "healthy",
            "corridor": (
                "India National Automotive Logistics Network"
                if resolved_scale == "v2_india"
                else "South India Automotive Logistics Corridor (benchmark graph)"
            ),
            "version": "3.0.0" if resolved_scale == "v2_india" else "2.0.0",
            "network_scale": resolved_scale,
            "persistence": "sqlite_file" if data_dir else "in_memory",
            "vector_backend": vector_store.backend_name,
            "encoder_backend": vector_store.encoder_backend,
            "grader_backend": stage_c.grader_backend,
            "nli_backend": stage_e.briefing_generator.entailment_backend,
            "fx_source": live_telemetry.fx_source,
            "telemetry_mode": live_telemetry.mode,
            "forecast_method": "seasonal_holt_winters_conformal",
            "default_scenario_mode": "monte_carlo_15",
            "policy_calibrated": "temperature_scaled",
            "propagation_tiers": "1,2,3",
        }

    @api.get("/registry", tags=["Registry"])
    def get_registry_entities() -> list[dict[str, Any]]:
        """Return all canonical entities (ports, plants, ICDs, CFSs, junctions)."""
        return [e.model_dump(mode="json") for e in registry.all_entities().values()]

    @api.get("/network", tags=["Network"])
    def get_network_summary() -> dict[str, Any]:
        """Return active corridor graph nodes and edges."""
        edges_list = [
            {
                "id": f"{u}_{v}_{attrs.get('key', 'default')}",
                "source": u,
                "target": v,
                "mode": attrs.get("mode", "ROAD"),
                "distance_km": attrs.get("distance_km", 0.0),
                "transit_time_hrs": attrs.get("transit_time_hrs"),
                "capacity_teu_per_day": attrs.get("capacity_teu_per_day"),
                "base_cost_per_teu": attrs.get("base_cost_per_teu"),
            }
            for u, v, attrs in graph_store.get_all_edges()
        ]
        return {
            "node_count": len(graph_store.get_all_nodes()),
            "edge_count": len(edges_list),
            "nodes": graph_store.get_all_nodes(),
            "edges": edges_list,
        }

    @api.get("/evidence/search", tags=["USKL"])
    def search_evidence(
        q: Annotated[str, Query(min_length=1, description="Semantic search query")],
        entity_id: Annotated[str | None, Query()] = None,
        region: Annotated[str | None, Query()] = None,
        hazard_type: Annotated[DisruptionEventType | None, Query()] = None,
        min_trust_tier: Annotated[TrustTier | None, Query()] = None,
        limit: Annotated[int, Query(ge=1, le=20)] = 5,
    ) -> list[dict[str, Any]]:
        """Query tagged semantic vector memory with metadata filters."""
        entity_ids = [entity_id] if entity_id else None
        results = vector_store.query(
            query_text=q,
            entity_ids=entity_ids,
            region=region,
            hazard_type=hazard_type,
            min_trust_tier=min_trust_tier,
            limit=limit,
        )
        return [item.model_dump(mode="json") for item in results]

    @api.post(
        "/events",
        response_model=IngestEventResponse,
        status_code=status.HTTP_201_CREATED,
        tags=["Events"],
    )
    def ingest_event(req: IngestEventRequest) -> IngestEventResponse:
        """
        Ingest a disruption alert via Stage A tool-isolated perception,
        resolve canonical entities, and record with corroboration merging.
        """
        if req.primary_entity_id and not registry.validate_id(req.primary_entity_id):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Specified primary_entity_id '{req.primary_entity_id}' does not exist in Canonical Entity Registry.",
            )

        signal = RawSignal(
            signal_id=f"SIG_{uuid.uuid4().hex[:10].upper()}",
            source_feed=req.source_feed,
            trust_tier=req.trust_tier,
            raw_headline=req.raw_headline,
            raw_text=req.raw_text,
            latitude=req.latitude,
            longitude=req.longitude,
            hint_entity_id=req.primary_entity_id,
            hint_event_type=req.event_type,
            hint_severity=req.severity,
            hint_duration_days=req.estimated_duration_days,
        )

        active_stage_a = (
            StageAEventPerception(
                registry=registry,
                extractor=LLMExtractorBackend(
                    llm_client=active_llm_client,
                    provider_override=req.llm_provider,
                ),
            )
            if req.enable_llm
            else stage_a
        )

        try:
            parsed_event = active_stage_a.parse_raw_signal(signal)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=str(exc),
            ) from exc

        extra_affected = [aid for aid in req.affected_entity_ids if registry.validate_id(aid)]
        if extra_affected:
            merged_affected = list(dict.fromkeys(parsed_event.affected_entity_ids + extra_affected))
            parsed_event = parsed_event.model_copy(update={"affected_entity_ids": merged_affected})

        saved_event = event_store.upsert_with_corroboration(parsed_event, force_activate=True)

        return IngestEventResponse(
            event_id=saved_event.event_id,
            primary_entity_id=saved_event.primary_entity_id,
            affected_entity_ids=saved_event.affected_entity_ids,
            event_type=saved_event.event_type,
            severity=saved_event.severity,
            confidence=saved_event.confidence,
            corroboration_count=saved_event.corroboration_count,
            status=saved_event.status,
        )

    def _index_signal_as_evidence(sig: RawSignal, parsed: DisruptionEvent) -> None:
        """Index a real ingested report so planning can cite it (source, date and URL are kept)."""
        digest = hashlib.sha1(sig.signal_id.encode("utf-8")).hexdigest()[:10].upper()
        publisher = str(sig.metadata.get("source") or sig.source_feed)
        snippet = f"{sig.raw_headline}. {sig.raw_text}".strip()
        if sig.source_url:
            snippet = f"{snippet} (source: {sig.source_url})"
        try:
            vector_store.add_document(
                EvidenceItem(
                    citation_id=f"CIT_LIVE_{digest}",
                    source=f"{publisher} ({sig.source_feed})",
                    trust_tier=sig.trust_tier,
                    entity_ids=[eid for eid in parsed.affected_entity_ids if registry.validate_id(eid)][:6],
                    snippet=snippet[:1200],
                    publication_date=sig.published_at.date().isoformat(),
                    supported_claims=[sig.raw_headline[:240]],
                    region=registry.get(parsed.primary_entity_id).region,
                    hazard_types=[parsed.event_type],
                    untrusted_quoted=True,
                )
            )
        except ValueError:
            pass

    def _run_feed_ingestion(use_fallback: bool) -> ReplayIngestResponse:
        national = resolved_scale == "v2_india"
        gdacs_adapter = GDACSAdapter()
        gdelt_adapter = GDELTRSSAdapter(registry=registry, national=national)
        # On the national network every port, ICD and plant is a weather monitoring point.
        weather_adapter = IMDWeatherAdapter(registry=registry if national else None)
        portwatch_adapter = PortWatchAnomalyDetector(
            timeseries_store=timeseries_store,
            registry=registry,
        )

        adapter_specs: list[tuple[str, Any]] = [
            ("GDACS Disasters", gdacs_adapter),
            ("GDELT / India News RSS", gdelt_adapter),
            ("IMD / Open-Meteo Weather", weather_adapter),
            ("IMF PortWatch AIS", portwatch_adapter),
        ]

        all_signals: list[RawSignal] = []
        source_statuses: list[dict[str, Any]] = []
        persisted_by_id: dict[str, DisruptionEvent] = {}

        for label, adapter in adapter_specs:
            # A live poll must only ingest real feed data: a source that is unreachable is
            # reported as "unavailable" instead of silently substituting bundled sample alerts.
            sigs = adapter.fetch(use_fallback=use_fallback, allow_fallback=use_fallback)
            all_signals.extend(sigs)
            grounded_count = 0
            for sig in sigs:
                try:
                    parsed = stage_a.parse_raw_signal(sig)
                except ValueError:
                    continue
                merged = event_store.upsert_with_corroboration(parsed)
                persisted_by_id[merged.event_id] = merged
                grounded_count += 1
                if not use_fallback:
                    _index_signal_as_evidence(sig, parsed)

            source_statuses.append(
                {
                    "source": label,
                    "fetch_mode": getattr(adapter, "last_fetch_mode", "fallback"),
                    "signals_fetched": len(sigs),
                    "corridor_events_grounded": grounded_count,
                    "fetched_at": getattr(adapter, "last_fetched_at", None),
                    "error": getattr(adapter, "last_error", None),
                }
            )

        responses = [
            IngestEventResponse(
                event_id=e.event_id,
                primary_entity_id=e.primary_entity_id,
                affected_entity_ids=e.affected_entity_ids,
                event_type=e.event_type,
                severity=e.severity,
                confidence=e.confidence,
                corroboration_count=e.corroboration_count,
                status=e.status,
            )
            for e in persisted_by_id.values()
        ]

        run_mode = "replay" if use_fallback else "live"
        feed_status_cache["last_polled_at"] = datetime.now(UTC).isoformat()
        feed_status_cache["last_mode"] = run_mode
        feed_status_cache["source_statuses"] = source_statuses
        if weather_adapter.last_telemetry:
            feed_status_cache["weather_telemetry"] = weather_adapter.last_telemetry
        if not use_fallback:
            live_telemetry.refresh_fx()
        with graph_lock:
            live_telemetry.apply_to_graph_store(
                graph_store,
                weather_telemetry=feed_status_cache.get("weather_telemetry"),
                # Replay mode must be reproducible: never mix live TomTom traffic into a replay.
                enable_traffic=not use_fallback,
            )
        feed_status_cache["live_telemetry"] = live_telemetry.summary()

        return ReplayIngestResponse(
            signals_collected=len(all_signals),
            events_persisted=len(responses),
            events=responses,
            mode=run_mode,
            source_statuses=source_statuses,
            weather_telemetry=list(feed_status_cache["weather_telemetry"]),
        )

    @api.get("/feeds/status", tags=["Events"])
    def get_feeds_status() -> dict[str, Any]:
        """Return live/replay ingestion feed status and network weather telemetry."""
        return dict(feed_status_cache)

    port_activity_state: dict[str, Any] = {"fetched_at": None, "error": None}

    @api.get("/ports/activity", tags=["Network"])
    def get_port_activity(days: int = Query(default=30, ge=3, le=60)) -> dict[str, Any]:
        """Measured daily vessel calls per port (IMF PortWatch AIS) with baseline and anomaly score.

        Loads the live PortWatch series on first use; later live feed syncs keep it current.
        Returns empty series (with the error) when PortWatch is unreachable; nothing is synthesised.
        """
        ports = sorted(registry.get_by_type(EntityType.PORT), key=lambda e: e.id)
        has_obs = any(timeseries_store.query_recent_series(p.id, window_days=1) for p in ports)
        if not has_obs and port_activity_state["fetched_at"] is None:
            detector = PortWatchAnomalyDetector(timeseries_store=timeseries_store, registry=registry)
            try:
                detector.fetch(use_fallback=False, allow_fallback=False)
                port_activity_state["error"] = detector.last_error
            except (ValueError, OSError) as exc:
                port_activity_state["error"] = f"{type(exc).__name__}: {exc}"
            port_activity_state["fetched_at"] = datetime.now(UTC).isoformat()

        def _baseline_calls(port: Any) -> float | None:
            # Live baseline (rolling year of PortWatch, refreshed weekly) when calibrated; otherwise the
            # value measured when the network was built.
            record = timeseries_store.get_baseline_record(port.id)
            if record is not None and port.id in calibrated_ports():
                return float(record["daily_vessel_calls"])
            measured = port.metadata.get("baseline_daily_vessel_calls")
            return float(measured) if measured is not None else None

        rows: list[dict[str, Any]] = []
        by_date: dict[str, float] = {}
        for p in ports:
            series = timeseries_store.query_recent_series(p.id, window_days=days)
            baseline = _baseline_calls(p)
            prior = [o.vessel_calls for o in series[:-1]]
            z = drop = None
            if len(prior) >= 3:
                mean_c = sum(prior) / len(prior)
                std_c = max(0.35, (sum((c - mean_c) ** 2 for c in prior) / len(prior)) ** 0.5)
                z = round((series[-1].vessel_calls - mean_c) / std_c, 2)
                drop = round(max(0.0, 1.0 - series[-1].vessel_calls / mean_c), 3) if mean_c > 0 else None
            for o in series:
                by_date[o.obs_date] = by_date.get(o.obs_date, 0.0) + o.vessel_calls
            rows.append({
                "id": p.id, "name": p.name, "region": p.region,
                "annual_teu": p.metadata.get("annual_teu"),
                "capacity_teu_per_day": p.capacity_teu_per_day,
                "capacity_basis": p.metadata.get("capacity_basis"),
                "baseline_daily_calls": baseline,
                "series": [{"date": o.obs_date, "calls": o.vessel_calls} for o in series],
                "latest_date": series[-1].obs_date if series else None,
                "latest_calls": series[-1].vessel_calls if series else None,
                "z_score": z, "drop_ratio": drop,
                "forecast": timeseries_store.forecast_entity_calls(p.id, horizon_days=7).model_dump(mode="json"),
            })
        network_baseline = sum(_baseline_calls(p) or 0.0 for p in ports)
        return {
            "source": "IMF PortWatch daily port calls (AIS)",
            "source_url": "https://portwatch.imf.org",
            "fetched_at": port_activity_state["fetched_at"] or feed_status_cache.get("last_polled_at"),
            "error": port_activity_state["error"],
            "ports": rows,
            "network_daily": [
                {"date": d, "calls": round(v, 1), "baseline": round(network_baseline, 1)}
                for d, v in sorted(by_date.items())
            ],
        }

    # --- Live port calibration from the full IMF PortWatch history (2019 onward) -------------------
    calibration_state: dict[str, Any] = {"running": False, "last_error": None, "last_summary": None}

    def calibrated_ports() -> set[str]:
        return {m["entity_id"] for m in timeseries_store.get_calibration_status()}

    def _run_port_calibration() -> dict[str, Any]:
        from asci.ingestion.portwatch_history import fetch_portwatch_history

        if calibration_state["running"]:
            return {"status": "already_running"}
        calibration_state["running"] = True
        try:
            observations, errors = fetch_portwatch_history(registry)
            if not observations:
                calibration_state["last_error"] = f"PortWatch history unavailable: {errors or 'no rows'}"
                return {"status": "unavailable", "errors": errors}
            summary = timeseries_store.calibrate_from_history(observations)
            summary["fetch_errors"] = errors
            calibration_state.update(last_error=None, last_summary=summary)
            return {"status": "calibrated", **summary}
        except Exception as exc:  # noqa: BLE001 - surfaced to the caller and the status endpoint
            calibration_state["last_error"] = f"{type(exc).__name__}: {exc}"
            return {"status": "failed", "error": calibration_state["last_error"]}
        finally:
            calibration_state["running"] = False

    def _calibration_stale(max_age_days: float = 7.0) -> bool:
        meta = timeseries_store.get_calibration_status()
        if not meta:
            return True
        newest = max(datetime.fromisoformat(m["updated_at"]) for m in meta)
        return (datetime.now(UTC) - newest).total_seconds() > max_age_days * 86400

    # Weekly auto-refresh in the background at startup (persisted when ASCI_DATA_DIR is set).
    # Skipped offline, under tests, or with ASCI_PORTWATCH_CALIBRATION=0.
    if (
        os.environ.get("ASCI_PORTWATCH_CALIBRATION", "1").strip().lower() not in ("0", "false", "no")
        and os.environ.get("ASCI_OFFLINE", "").strip().lower() not in ("1", "true", "yes")
        and "PYTEST_CURRENT_TEST" not in os.environ
        and _calibration_stale()
    ):
        threading.Thread(target=_run_port_calibration, name="portwatch-calibration", daemon=True).start()

    @api.post("/ports/calibrate", tags=["Network"])
    def calibrate_ports() -> dict[str, Any]:
        """Refit every port baseline and recovery curve from the full IMF PortWatch history now."""
        return _run_port_calibration()

    @api.get("/ports/calibration", tags=["Network"])
    def get_port_calibration() -> dict[str, Any]:
        """Where each port's baseline and recovery curve came from (measured vs prior), and when."""
        return {
            "running": calibration_state["running"],
            "last_error": calibration_state["last_error"],
            "ports": timeseries_store.get_calibration_status(),
        }

    @api.get("/ports/{entity_id}/forecast", tags=["Network"])
    def get_port_forecast(
        entity_id: str,
        horizon_days: int = Query(default=7, ge=1, le=21),
    ) -> dict[str, Any]:
        """7-day Holt-Winters + 90% split-conformal vessel-call forecast for a canonical port."""
        if not registry.validate_id(entity_id):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Entity '{entity_id}' not found in active registry.",
            )
        return timeseries_store.forecast_entity_calls(
            entity_id,
            horizon_days=horizon_days,
        ).model_dump(mode="json")

    _osrm_cache: dict[str, Any] = {}

    def _osrm_direct_leg(a: str, b: str) -> dict[str, Any] | None:
        if not _osrm_cache:
            path = Path(__file__).resolve().parents[3] / "data" / "seeds" / "india_sources.json"
            if resolved_scale != "v2_india" or not path.is_file():
                _osrm_cache["order"] = []
            else:
                import json as _json

                data = _json.loads(path.read_text(encoding="utf-8"))
                _osrm_cache.update(order=data.get("osrm_node_order", []), dist=data.get("osrm_distance_km", []),
                                   road_usd_km=data.get("derived_constants", {}).get("road_cost_usd_per_teu_km"),
                                   road_cap=data.get("derived_constants", {}).get("road_capacity_teu_per_day_per_direction"))
        order = _osrm_cache["order"]
        if a not in order or b not in order or not _osrm_cache.get("road_usd_km"):
            return None
        d = _osrm_cache["dist"][order.index(a)][order.index(b)]
        if not d:
            return None
        w_map = {str(w["entity_id"]): w for w in feed_status_cache.get("weather_telemetry", []) if w.get("entity_id")}
        spd_factor, _, w_cost_factor = live_telemetry.weather_edge_factors(
            "ROAD", w_map.get(a), w_map.get(b)
        )
        return {
            "mode": "ROAD",
            "distance_km": round(d, 1),
            "transit_time_hrs": round((d / 37.5) / max(0.20, spd_factor), 2),
            "base_cost_per_teu": round(d * _osrm_cache["road_usd_km"] * live_telemetry.cost_multiplier * w_cost_factor, 2),
            "direct_osrm": True,
        }

    def _resolve_place(raw: str):
        raw = (raw or "").strip()
        if registry.validate_id(raw):
            return registry.get(raw)
        return registry.resolve_name(raw)

    def _port_anomalies() -> dict[str, float]:
        """Latest PortWatch z-score per port (only ports with >= 4 measured days)."""
        out: dict[str, float] = {}
        for p in registry.get_by_type(EntityType.PORT):
            series = timeseries_store.query_recent_series(p.id, window_days=30)
            prior = [o.vessel_calls for o in series[:-1]]
            if len(prior) < 3:
                continue
            mean_c = sum(prior) / len(prior)
            std_c = max(0.35, (sum((c - mean_c) ** 2 for c in prior) / len(prior)) ** 0.5)
            out[p.id] = round((series[-1].vessel_calls - mean_c) / std_c, 2)
        return out

    @api.get("/routes", tags=["Network"])
    def find_routes(
        source: Annotated[str, Query(min_length=1, description="Entity id or name, e.g. PORT_JNPA or 'Mundra'")],
        destination: Annotated[str, Query(min_length=1)],
        max_hops: Annotated[int, Query(ge=1, le=5)] = 3,
        limit: Annotated[int, Query(ge=1, le=100)] = 30,
    ) -> dict[str, Any]:
        """Every route between two network places, with the live disruptions on each.

        Distances, transit times, costs and modes are the network's link attributes. Disruptions
        are the active ingested events, non-green weather forecasts and PortWatch call drops at
        nodes the route passes through. Nothing is estimated beyond the stored link data.
        Road links are treated as usable in both directions; rail services only as published.
        """
        src = _resolve_place(source)
        dst = _resolve_place(destination)
        if src is None or dst is None:
            raise HTTPException(status_code=404, detail=f"Unknown place: {source if src is None else destination}")
        if src.id == dst.id:
            raise HTTPException(status_code=400, detail="Source and destination are the same place.")

        adjacency: dict[str, list[tuple[str, dict[str, Any]]]] = {}
        for u, v, attrs in graph_store.get_all_edges():
            if not attrs.get("active", True):
                continue
            adjacency.setdefault(u, []).append((v, attrs))
            if str(attrs.get("mode", "ROAD")).upper() == "ROAD":
                adjacency.setdefault(v, []).append((u, attrs))

        found: list[list[tuple[str, str, dict[str, Any]]]] = []

        def walk(node: str, visited: set[str], legs: list[tuple[str, str, dict[str, Any]]]) -> None:
            if len(found) >= 400:
                return
            if node == dst.id:
                found.append(list(legs))
                return
            if len(legs) >= max_hops:
                return
            for nxt, attrs in adjacency.get(node, []):
                if nxt in visited:
                    continue
                # Factories are endpoints, never transit stops.
                if nxt != dst.id and registry.get(nxt).entity_type == EntityType.PLANT:
                    continue
                visited.add(nxt)
                legs.append((node, nxt, attrs))
                walk(nxt, visited, legs)
                legs.pop()
                visited.discard(nxt)

        walk(src.id, {src.id}, [])

        # Direct road option between any two places, from the OSRM road-distance matrix fetched at
        # network build time, priced and timed with the same cited constants as the network links.
        if not any(len(legs) == 1 and str(legs[0][2].get("mode")) == "ROAD" for legs in found):
            direct = _osrm_direct_leg(src.id, dst.id)
            if direct is not None:
                found.append([(src.id, dst.id, direct)])

        active_events = [e for e in event_store.list_events() if e.status in (EventStatus.NEW, EventStatus.UPDATED)]
        weather_by_node = {
            w["entity_id"]: w for w in feed_status_cache.get("weather_telemetry", [])
            if w.get("alert_color") not in (None, "GREEN")
        }
        port_z = _port_anomalies()

        endpoints = {src.id, dst.id}
        endpoint_disruptions: dict[tuple[str, str, str], dict[str, Any]] = {}
        routes: list[dict[str, Any]] = []
        for legs in found:
            nodes = [legs[0][0]] + [leg[1] for leg in legs]
            disruptions: list[dict[str, Any]] = []
            for ev in active_events:
                hit = [n for n in nodes if n in ev.affected_entity_ids]
                if hit:
                    # Attribute the event to a stop the route could avoid when it touches one.
                    at = next((n for n in hit if n not in endpoints), hit[0])
                    disruptions.append({
                        "kind": "EVENT", "at": at, "at_name": registry.get(at).name,
                        "severity": ev.severity, "title": ev.raw_headline, "source": ev.source_feed,
                        "url": (ev.source_urls or [None])[0], "event_id": ev.event_id,
                        "event_type": ev.event_type.value, "duration_days": ev.estimated_duration_days,
                    })
            for n in nodes:
                w = weather_by_node.get(n)
                if w:
                    disruptions.append({
                        "kind": "WEATHER", "at": n, "at_name": registry.get(n).name,
                        "severity": {"YELLOW": 0.38, "ORANGE": 0.62, "RED": 0.85}.get(w["alert_color"], 0.5),
                        "title": f"{w['alert_color']} weather forecast: rain {w['rain_mm']} mm, wind {w['wind_kmh']} km/h ({w['obs_date']})",
                        "source": "Open-Meteo", "url": None,
                    })
                z = port_z.get(n)
                if z is not None and z <= -2.0:
                    disruptions.append({
                        "kind": "PORT_ACTIVITY", "at": n, "at_name": registry.get(n).name,
                        "severity": min(0.9, round(abs(z) / 4, 2)),
                        "title": f"PortWatch vessel calls well below recent days (z = {z})",
                        "source": "IMF PortWatch", "url": "https://portwatch.imf.org",
                    })
            # Disruptions at the source or destination hit every route equally, so they are reported once
            # (endpoint_disruptions) and do not drive the ranking. Routes compete on what they can avoid.
            on_route: list[dict[str, Any]] = []
            for d in disruptions:
                if d["at"] in endpoints:
                    endpoint_disruptions.setdefault((d["kind"], d["at"], d["title"]), d)
                else:
                    on_route.append(d)
            disruptions = on_route
            # Combined exposure: chance at least one on-route disruption bites, treating severities as
            # independent probabilities. 0 = clear; it grows with both the number and severity of hits.
            survive = 1.0
            for d in disruptions:
                survive *= 1.0 - max(0.0, min(1.0, float(d["severity"])))
            exposure = round(1.0 - survive, 4)
            worst = max((d["severity"] for d in disruptions), default=0.0)
            has_event = any(d["kind"] == "EVENT" for d in disruptions)
            status_label = (
                "SEVERE" if has_event and worst >= 0.8
                else "DISRUPTED" if has_event
                else "WATCH" if disruptions
                else "CLEAR"
            )
            routes.append({
                "nodes": [{"id": n, "name": registry.get(n).name, "type": registry.get(n).entity_type.value,
                           "region": registry.get(n).region} for n in nodes],
                "legs": [{"from": a, "to": b, "mode": at.get("mode", "ROAD"),
                          "distance_km": at.get("distance_km"), "transit_time_hrs": at.get("transit_time_hrs"),
                          "cost_usd_per_teu": at.get("base_cost_per_teu")} for a, b, at in legs],
                "modes": sorted({str(at.get("mode", "ROAD")) for _, _, at in legs}),
                "distance_km": round(sum(float(at.get("distance_km") or 0) for _, _, at in legs), 1),
                "transit_time_hrs": round(sum(float(at.get("transit_time_hrs") or 0) for _, _, at in legs), 1),
                "cost_usd_per_teu": round(sum(float(at.get("base_cost_per_teu") or 0) for _, _, at in legs), 2),
                "status": status_label,
                "worst_severity": worst,
                "disruption_exposure": exposure,
                "disruptions": disruptions,
                "recommended": False,
            })
        # Drop detours: anything more than 1.6x the shortest route's distance is not a practical option.
        if routes:
            shortest = min(r["distance_km"] for r in routes)
            routes = [r for r in routes if r["distance_km"] <= 1.6 * shortest + 50]
        # Least disruption first, then fastest, then cheapest.
        routes.sort(key=lambda r: (r["disruption_exposure"], r["transit_time_hrs"], r["cost_usd_per_teu"]))
        recommendation: dict[str, Any] | None = None
        if routes:
            best = routes[0]
            best["recommended"] = True
            peers = [r for r in routes[1:] if r["disruption_exposure"] == best["disruption_exposure"]]
            if best["disruption_exposure"] == 0.0:
                why = "No disruption reported at any intermediate stop"
            else:
                why = f"Lowest disruption exposure of {len(routes)} routes ({round(best['disruption_exposure'] * 100)}%)"
            if peers:
                why += f"; fastest of {len(peers) + 1} equally exposed routes"
            recommendation = {"index": 0, "reason": why + "."}
        return {
            "recommendation": recommendation,
            "endpoint_disruptions": list(endpoint_disruptions.values()),
            "source": {"id": src.id, "name": src.name, "region": src.region, "type": src.entity_type.value},
            "destination": {"id": dst.id, "name": dst.name, "region": dst.region, "type": dst.entity_type.value},
            "route_count": len(routes),
            "routes": routes[:limit],
            "feeds_last_polled_at": feed_status_cache.get("last_polled_at"),
            "basis": "Link distances from OSRM, truck speed 37.5 km/h, rail 25-50 km/h, cited freight costs "
                     "(see /sources). Disruptions: active events, Open-Meteo alerts, PortWatch drops.",
        }

    sources_path = Path(__file__).resolve().parents[3] / "data" / "seeds" / "india_sources.json"

    @api.get("/sources", tags=["Network"])
    def get_data_sources() -> dict[str, Any]:
        """Citations, model parameters and build metadata behind the loaded network."""
        if resolved_scale != "v2_india" or not sources_path.is_file():
            return {"network_scale": resolved_scale, "citations": {}, "model_parameters": {},
                    "note": "Benchmark topology: authored South India test graph, not built from public data."}
        import json as _json

        data = _json.loads(sources_path.read_text(encoding="utf-8"))
        return {
            "network_scale": resolved_scale,
            "built_at": data.get("built_at"),
            "citations": data.get("citations", {}),
            "model_parameters": data.get("model_parameters", {}),
            "derived_constants": data.get("derived_constants", {}),
            "fx": data.get("fx"),
            "live_telemetry": live_telemetry.summary(),
        }

    @api.post("/telemetry/refresh", tags=["Network"])
    def refresh_live_telemetry() -> dict[str, Any]:
        """Refresh live ECB USD/INR FX, weather-coupled speed/cost factors, and optional traffic flow."""
        live_telemetry.refresh_fx(force=True)
        with graph_lock:
            summary = live_telemetry.apply_to_graph_store(
                graph_store,
                weather_telemetry=feed_status_cache.get("weather_telemetry"),
            )
        feed_status_cache["live_telemetry"] = summary
        return summary

    @api.post("/ingest/replay", response_model=ReplayIngestResponse, tags=["Events"])
    def replay_ingestion_feeds(use_fallback: bool = True) -> ReplayIngestResponse:
        """
        Poll GDACS, GDELT/RSS, IMD/Open-Meteo Weather, and PortWatch anomaly detectors,
        run Stage A perception, and upsert grounded events into SQLiteEventStore.
        """
        return _run_feed_ingestion(use_fallback=use_fallback)

    @api.post("/ingest/live", response_model=ReplayIngestResponse, tags=["Events"])
    def poll_live_feeds() -> ReplayIngestResponse:
        """Poll live internet feeds (GDACS, GDELT/Google News RSS, Open-Meteo, PortWatch)."""
        return _run_feed_ingestion(use_fallback=False)

    @api.get("/events", tags=["Events"])
    def list_events(
        event_status: Annotated[EventStatus | None, Query()] = None,
    ) -> list[dict[str, Any]]:
        """List disruption events, optionally filtered by lifecycle status."""
        return [e.model_dump(mode="json") for e in event_store.list_events(status=event_status)]

    @api.get("/events/{event_id}", tags=["Events"])
    def get_event(event_id: str) -> dict[str, Any]:
        """Retrieve structured event by ID."""
        event = event_store.get_event(event_id)
        if not event:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Event '{event_id}' not found.",
            )
        return event.model_dump(mode="json")

    @api.post("/events/{event_id}/plan", response_model=PlanResponse, tags=["Planning"])
    def generate_plan(event_id: str, req: GeneratePlanRequest) -> PlanResponse:
        """Execute end-to-end pipeline for an ingested disruption event."""
        event = event_store.get_event(event_id)
        if not event:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Event '{event_id}' not found.",
            )

        session_id = req.session_id or f"SESS_{uuid.uuid4().hex.upper()}"
        if session_id in state_cache or decision_store.get_traces_for_session(session_id):
            raise HTTPException(status_code=409, detail="Session ID already exists")
        cfg = PipelineConfig(
            lambda_cost_budget=req.lambda_cost_budget,
            random_seed=req.random_seed,
            k_hop_neighborhood=req.k_hop_neighborhood,
            risk_mode=req.risk_mode,
            cvar_alpha=req.cvar_alpha,
            solver_type=req.solver_type,
            propagation_tier=req.propagation_tier,
            network_scale=resolved_scale,  # type: ignore[arg-type]
            enable_llm=req.enable_llm,
            llm_provider=req.llm_provider,
            controller_mode=req.controller_mode,
            scenario_sampling_mode=req.scenario_sampling_mode,
            scenario_count=req.scenario_count,
        )
        rng = random.Random(cfg.random_seed)

        initial_state = PipelineState(
            session_id=session_id,
            status=PipelineStatus.PERCEIVED,
            event=event,
        )

        state_cache[session_id] = initial_state
        recorded_steps = 0

        def record_progress(current: PipelineState) -> None:
            nonlocal recorded_steps
            decision_store.record_trace(session_id, current.trace[recorded_steps:])
            recorded_steps = len(current.trace)
            state_cache[session_id] = current

        with graph_lock:
            final_state, _ = pipeline.run(initial_state, cfg, rng, on_step=record_progress)

        if final_state.candidate_plan:
            decision_store.save_plan(
                plan=final_state.candidate_plan,
                session_id=session_id,
                event_id=event.event_id,
                status=final_state.status.value,
                verification=final_state.verification_report,
            )
        state_cache[session_id] = final_state
        record_progress(final_state)

        return PlanResponse(
            session_id=session_id,
            event_id=event.event_id,
            status=final_state.status,
            plan=final_state.candidate_plan,
            verification=final_state.verification_report,
            dashboard=final_state.dashboard_payload,
            compute_cost=final_state.compute_cost,
            step_count=final_state.step_count,
        )

    @api.get("/plans/{plan_id}", tags=["Planning"])
    def get_plan(plan_id: str) -> dict[str, Any]:
        """Retrieve persisted mitigation plan."""
        plan = decision_store.get_plan(plan_id)
        if not plan:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Plan '{plan_id}' not found.",
            )
        return plan.model_dump(mode="json")

    @api.post(
        "/decisions",
        response_model=RecordDecisionResponse,
        status_code=status.HTTP_201_CREATED,
        tags=["Planning"],
    )
    def record_human_decision(req: RecordDecisionRequest) -> RecordDecisionResponse:
        """Record human planner Approve/Edit/Reject decision to Decision Memory."""
        plan = decision_store.get_plan(req.plan_id)
        if not plan:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Plan '{req.plan_id}' not found.",
            )
        dec_id = decision_store.record_human_decision(
            plan_id=req.plan_id,
            session_id=req.session_id,
            decision=req.decision,
            planner_id=req.planner_id,
            comments=req.comments,
            modifications=req.modifications,
        )

        indexed_citation_id: str | None = None
        updated_status: str | None = None
        if req.decision in ("APPROVE", "EDIT"):
            plan_meta = decision_store.get_plan_metadata(req.plan_id)
            linked_event = (
                event_store.get_event(plan_meta["event_id"])
                if plan_meta and plan_meta.get("event_id")
                else None
            )
            if linked_event is not None:
                indexed_doc = vector_store.index_validated_decision_playbook(
                    event=linked_event,
                    plan=plan,
                    decision=req.decision,
                    planner_id=req.planner_id,
                    comments=req.comments,
                    modifications=req.modifications,
                )
                indexed_citation_id = indexed_doc.citation_id
                if req.decision == "APPROVE":
                    mitigated = event_store.mitigate_event(
                        linked_event.event_id,
                        plan_id=req.plan_id,
                    )
                    if mitigated is not None:
                        updated_status = mitigated.status.value

        return RecordDecisionResponse(
            decision_id=dec_id,
            plan_id=req.plan_id,
            session_id=req.session_id,
            decision=req.decision,
            planner_id=req.planner_id,
            indexed_citation_id=indexed_citation_id,
            event_status=updated_status,
        )

    @api.post(
        "/events/{event_id}/mitigate",
        response_model=MitigateEventResponse,
        tags=["Planning"],
    )
    def mitigate_event(event_id: str, req: MitigateEventRequest) -> MitigateEventResponse:
        """Apply an optimized mitigation plan and transition the disruption to MITIGATED."""
        event = event_store.get_event(event_id)
        if not event:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Event '{event_id}' not found.",
            )

        resolved_plan_id = req.plan_id
        resolved_session_id = req.session_id or f"SESS_MITIGATE_{uuid.uuid4().hex[:6].upper()}"
        plan = decision_store.get_plan(resolved_plan_id) if resolved_plan_id else None

        if plan is None:
            cfg = PipelineConfig(network_scale=resolved_scale)  # type: ignore[arg-type]
            rng = random.Random(cfg.random_seed)
            init_state = PipelineState(
                session_id=resolved_session_id,
                status=PipelineStatus.PERCEIVED,
                event=event,
            )
            with graph_lock:
                final_state, _ = pipeline.run(init_state, cfg, rng)
            plan = final_state.candidate_plan
            if plan:
                resolved_plan_id = plan.plan_id
                decision_store.save_plan(
                    plan=plan,
                    session_id=resolved_session_id,
                    event_id=event.event_id,
                    status=final_state.status.value,
                    verification=final_state.verification_report,
                )
                decision_store.record_trace(resolved_session_id, final_state.trace)

        dec_id: int | None = None
        indexed_citation_id: str | None = None
        if plan is not None:
            dec_id = decision_store.record_human_decision(
                plan_id=plan.plan_id,
                session_id=resolved_session_id,
                decision="APPROVE",
                planner_id=req.planner_id,
                comments=req.comments or f"Applied mitigation plan {plan.plan_id} to resolve disruption.",
                modifications={"applied_to_event": event_id},
            )
            indexed_doc = vector_store.index_validated_decision_playbook(
                event=event,
                plan=plan,
                decision="APPROVE",
                planner_id=req.planner_id,
                comments=req.comments or "Control tower mitigation applied",
                modifications={},
            )
            indexed_citation_id = indexed_doc.citation_id

        updated_event = event_store.mitigate_event(event_id, plan_id=resolved_plan_id)
        assert updated_event is not None
        return MitigateEventResponse(
            event=updated_event,
            plan_id=resolved_plan_id,
            decision_id=dec_id,
            indexed_citation_id=indexed_citation_id,
        )

    @api.post("/events/{event_id}/reopen", tags=["Events"])
    def reopen_event(event_id: str) -> dict[str, Any]:
        """Reopen a mitigated or retracted disruption back to active monitoring."""
        updated = event_store.reopen_event(event_id)
        if not updated:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Event '{event_id}' not found.",
            )
        return updated.model_dump(mode="json")

    @api.get("/traces/{session_id}", tags=["Planning"])
    def get_traces(session_id: str) -> list[dict[str, Any]]:
        """Retrieve chronological operator trace entries for a session."""
        traces = decision_store.get_traces_for_session(session_id)
        if not traces and session_id in state_cache:
            traces = [t.model_dump(mode="json") for t in state_cache[session_id].trace]
        return traces

    @api.get("/decisions", tags=["Planning"])
    def list_decisions(
        plan_id: str | None = Query(default=None),
        limit: int = Query(default=20, ge=1, le=100),
    ) -> list[dict[str, Any]]:
        """Retrieve recent human planner decisions from Decision Memory (Loop L2)."""
        return decision_store.list_recent_decisions(limit=limit, plan_id=plan_id)

    @api.get("/export/workbook", tags=["Analytics"])
    def export_audit_workbook(
        session_id: str | None = Query(default=None),
        plan_id: str | None = Query(default=None),
    ) -> Response:
        """Export a 6-sheet Excel workbook covering summary, routes, disruptions, decisions, risk, and traces."""
        target_state: PipelineState | None = state_cache.get(session_id) if session_id else None
        if target_state is None and plan_id:
            for cached in reversed(list(state_cache.values())):
                if cached.candidate_plan and cached.candidate_plan.plan_id == plan_id:
                    target_state = cached
                    break
        if target_state is None:
            for cached in reversed(list(state_cache.values())):
                if cached.candidate_plan is not None:
                    target_state = cached
                    break

        fallback_plan = decision_store.get_plan(plan_id) if (plan_id and target_state is None) else None
        events_all = event_store.list_events()
        decisions_all = decision_store.list_recent_decisions(limit=200)
        xlsx_bytes = build_audit_workbook_bytes(
            registry=registry,
            events=events_all,
            decisions=decisions_all,
            live_telemetry=live_telemetry.summary(),
            network_scale=resolved_scale,
            plan_state=target_state,
            fallback_plan=fallback_plan,
        )
        tag = (
            (target_state.candidate_plan.plan_id if target_state and target_state.candidate_plan else None)
            or plan_id
            or resolved_scale
        )
        safe_tag = "".join(ch for ch in str(tag) if ch.isalnum() or ch in ("_", "-")) or "report"
        return Response(
            content=xlsx_bytes,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={
                "Content-Disposition": f'attachment; filename="asci_control_tower_report_{safe_tag}.xlsx"'
            },
        )

    @api.get("/evidence/{citation_id}", tags=["USKL"])
    def get_evidence_detail(citation_id: str) -> dict[str, Any]:
        """Retrieve full evidence item metadata and linked port recovery curves."""
        doc = vector_store.get_document(citation_id)
        if not doc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Evidence citation '{citation_id}' not found.",
            )
        data = doc.model_dump(mode="json")
        port_curves: dict[str, Any] = {}
        for eid in doc.entity_ids:
            ent = registry.get(eid)
            if ent and ent.entity_type.value == "PORT":
                for hz in doc.hazard_types:
                    curve = timeseries_store.get_recovery_curve(eid, hz.value)
                    if curve:
                        port_curves[f"{eid}_{hz.value}"] = curve
        data["recovery_curves"] = port_curves
        return data

    @api.post("/outcomes", tags=["USKL"])
    def record_outcome(
        entity_id: Annotated[str, Query()],
        hazard_type: Annotated[str, Query()],
        day_offset: Annotated[int, Query(ge=0, le=90)],
        observed_teu: Annotated[float, Query(ge=0.0)],
        vessel_calls: Annotated[float | None, Query(ge=0.0, description="Omit if not observed")] = None,
        obs_date: Annotated[str, Query()] = "",
    ) -> dict[str, Any]:
        """Record realized post-event outcome & recalibrate USKL recovery curves (Loop L1)."""
        if not registry.validate_id(entity_id):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Specified entity_id '{entity_id}' not in Canonical Entity Registry.",
            )
        eff_date = obs_date or datetime.now(UTC).strftime("%Y-%m-%d")
        return timeseries_store.record_realized_outcome(
            entity_id=entity_id,
            hazard_type=hazard_type,
            day_offset=day_offset,
            observed_teu=observed_teu,
            vessel_calls=vessel_calls,
            obs_date=eff_date,
        )

    @api.get("/outcomes/{entity_id}", tags=["USKL"])
    def get_outcomes_for_entity(
        entity_id: str,
        window_days: Annotated[int, Query(ge=1, le=90)] = 30,
    ) -> dict[str, Any]:
        """Query current baseline, recovery curves, and recent observations for an entity."""
        if not registry.validate_id(entity_id):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Specified entity_id '{entity_id}' not in Canonical Entity Registry.",
            )
        baseline = timeseries_store.get_baseline_record(entity_id)
        series = timeseries_store.query_recent_series(entity_id, window_days=window_days)
        curves = {
            "HAZARD_PORT": timeseries_store.get_recovery_curve(entity_id, "HAZARD_PORT"),
            "HAZARD_WEATHER": timeseries_store.get_recovery_curve(entity_id, "HAZARD_WEATHER"),
        }
        calibration = next(
            (m for m in timeseries_store.get_calibration_status() if m["entity_id"] == entity_id), None
        )
        return {
            "entity_id": entity_id,
            "baseline": baseline,
            "calibration": calibration,
            "recovery_curves": curves,
            "recent_observations": [
                {
                    "entity_id": s.entity_id,
                    "obs_date": s.obs_date,
                    "vessel_calls": s.vessel_calls,
                    "teu_volume": s.teu_volume,
                    "teu_source": s.teu_source,
                    "source": s.source,
                }
                for s in series
            ],
        }

    @api.post("/whatif", response_model=WhatIfResponse, tags=["Planning"])
    def run_whatif(req: WhatIfRequest) -> WhatIfResponse:
        """
        Execute in-memory sensitivity re-optimization without mutating persisted event store.
        Evaluates Stage B -> Stage C -> Stage D with custom node capacity multiplier & duration.
        """
        if not registry.validate_id(req.target_entity_id):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Target entity '{req.target_entity_id}' not found in Canonical Entity Registry.",
            )

        rng = random.Random(42)
        session_id = f"WHATIF_{uuid.uuid4().hex[:8].upper()}"

        base_event: DisruptionEvent | None = None
        if req.event_id:
            base_event = event_store.get_event(req.event_id)

        if base_event is None:
            base_event = DisruptionEvent(
                event_id=f"EVT_WHATIF_{uuid.uuid4().hex[:8].upper()}",
                primary_entity_id=req.target_entity_id,
                affected_entity_ids=[req.target_entity_id],
                event_type=DisruptionEventType.HAZARD_PORT,
                severity=round(1.0 - req.capacity_multiplier, 3),
                confidence=0.95,
                estimated_duration_days=req.duration_days,
                source_feed="WHATIF_SENSITIVITY_SANDBOX",
                trust_tier=TrustTier.TIER_B,
                raw_headline=f"What-If Override: {req.target_entity_id} at {int(req.capacity_multiplier * 100)}% capacity for {req.duration_days:.1f}d",
                raw_text=f"What-If synthetic disruption override for {req.target_entity_id} with remaining capacity {req.capacity_multiplier} for {req.duration_days} days.",
                status=EventStatus.NEW,
            )
        else:
            base_event = base_event.model_copy(
                update={
                    "event_id": f"EVT_WHATIF_{uuid.uuid4().hex[:8].upper()}",
                    "severity": round(1.0 - req.capacity_multiplier, 3),
                    "estimated_duration_days": req.duration_days,
                    "raw_headline": f"[What-If] {base_event.raw_headline}",
                }
            )

        cfg = PipelineConfig(
            lambda_cost_budget=0.05,
            random_seed=rng.randint(1, 9999),
            k_hop_neighborhood=req.propagation_tier,
            risk_mode=req.risk_mode,
            cvar_alpha=0.90,
            propagation_tier=req.propagation_tier,
            network_scale=resolved_scale,  # type: ignore[arg-type]
        )

        initial_state = PipelineState(
            session_id=session_id,
            event=base_event,
        )

        try:
            with graph_lock:
                b_state, _ = stage_b.run(initial_state, cfg, rng)
                c_state, _ = stage_c.run(b_state, cfg, rng)
                d_state, _ = stage_d.run(c_state, cfg, rng)
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"What-If optimization failed: {exc}",
            ) from exc

        sim_plan = d_state.candidate_plan
        sim_cost = sim_plan.objective_cost if sim_plan else 0.0

        def _rail_share_pct(plan_obj: Any) -> float:
            if plan_obj is None:
                return 0.0
            if "INTERMODAL_RAIL" in plan_obj.mode_split:
                return round(plan_obj.mode_split["INTERMODAL_RAIL"] * 100.0, 1)
            total_flow = sum(a.flow_teu for a in plan_obj.allocations)
            rail_flow = sum(
                a.flow_teu
                for a in plan_obj.allocations
                if getattr(a.mode, "value", str(a.mode)) in ("RAIL", "INTERMODAL_RAIL")
            )
            return round((rail_flow / max(1.0, total_flow)) * 100.0, 1)

        # Without a baseline plan the "deltas" are measured against zero (i.e. absolute values),
        # matching prior behaviour; with one, all three are true differences.
        baseline_cost = 0.0
        baseline_unmet = 0.0
        baseline_rail = 0.0
        if req.baseline_plan_id:
            bp = decision_store.get_plan(req.baseline_plan_id)
            if bp:
                baseline_cost = bp.objective_cost
                baseline_unmet = float(bp.unmet_demand_teu)
                baseline_rail = _rail_share_pct(bp)

        cost_delta = round(sim_cost - baseline_cost, 2)
        unmet_delta = round((float(sim_plan.unmet_demand_teu) if sim_plan else 0.0) - baseline_unmet, 2)
        rail_share = round(_rail_share_pct(sim_plan) - baseline_rail, 1)

        return WhatIfResponse(
            simulated_plan=sim_plan,
            verification=d_state.verification_report,
            cost_delta=cost_delta,
            unmet_demand_delta_teu=unmet_delta,
            rail_share_delta_pct=rail_share,
            baseline_total_cost=baseline_cost,
            simulated_total_cost=sim_cost,
        )

    @api.post("/optimize/pareto", tags=["Planning"])
    def optimize_pareto_frontier(req: ParetoFrontierRequest) -> dict[str, Any]:
        """
        Compute the multi-objective Cost vs. Carbon (CO2e) vs. Tail-Risk (CVaR) Pareto frontier
        across shadow carbon prices using Google OR-Tools GLOP.
        """
        target_event: DisruptionEvent | None = None
        if req.event_id:
            target_event = event_store.get_event(req.event_id)
            if target_event is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Event '{req.event_id}' not found.",
                )
        else:
            active_evs = [
                e for e in event_store.list_events() if e.status in (EventStatus.NEW, EventStatus.UPDATED)
            ]
            if active_evs:
                target_event = max(active_evs, key=lambda e: e.severity)

        if target_event is None:
            first_port = registry.get_by_type(EntityType.PORT)[0]
            target_event = DisruptionEvent(
                event_id="EVT_PARETO_BASELINE",
                primary_entity_id=first_port.id,
                affected_entity_ids=[],
                event_type=DisruptionEventType.HAZARD_PORT,
                severity=0.0,
                confidence=1.0,
                estimated_duration_days=3.0,
                source_feed="PARETO_BASELINE",
                trust_tier=TrustTier.TIER_A,
                raw_headline="Unperturbed national corridor baseline",
                raw_text="Baseline multi-objective Cost vs. Carbon Pareto evaluation.",
                status=EventStatus.NEW,
            )

        rng = random.Random(42)
        cfg = PipelineConfig(
            lambda_cost_budget=0.05,
            random_seed=42,
            k_hop_neighborhood=req.propagation_tier,
            risk_mode=req.risk_mode,
            cvar_alpha=0.90,
            propagation_tier=req.propagation_tier,
            network_scale=resolved_scale,  # type: ignore[arg-type]
        )
        init_state = PipelineState(
            session_id=f"PARETO_{uuid.uuid4().hex[:8].upper()}",
            event=target_event,
        )
        prices = tuple(req.carbon_prices) if req.carbon_prices else None
        with graph_lock:
            b_state, _ = stage_b.run(init_state, cfg, rng)
            c_state, _ = stage_c.run(b_state, cfg, rng)
            return stage_d.compute_pareto_frontier(c_state, cfg, carbon_prices=prices)

    @api.post("/copilot/ask", tags=["Intelligence"])
    def ask_corridor_copilot(req: CopilotAskRequest) -> dict[str, Any]:
        """
        Ask natural-language operational questions over live corridor state, active plans,
        PortWatch anomalies, and FAISS evidence with sentence-level DeBERTa-v3 NLI verification.
        """
        active_plan: MitigationPlan | None = None
        if req.plan_id:
            active_plan = decision_store.get_plan(req.plan_id)
        if active_plan is None and state_cache:
            for cached_state in reversed(list(state_cache.values())):
                if cached_state.candidate_plan is not None:
                    active_plan = cached_state.candidate_plan
                    break
        if active_plan is None:
            recent_decisions = decision_store.list_recent_decisions(limit=1)
            if recent_decisions:
                active_plan = decision_store.get_plan(recent_decisions[0]["plan_id"])

        try:
            return copilot.ask(
                req.question,
                active_plan=active_plan,
                port_anomalies=_port_anomalies(),
                enable_llm=req.enable_llm,
                provider_override=req.llm_provider,
            )
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    @api.get("/network/vulnerability", tags=["Network"])
    def get_network_vulnerability(
        shock_severity: Annotated[float, Query(ge=0.2, le=1.0)] = 0.85,
        duration_days: Annotated[float, Query(ge=1.0, le=14.0)] = 4.0,
        refresh: bool = False,
    ) -> dict[str, Any]:
        """
        N-1 Pre-Mortem Vulnerability & Single-Point-of-Failure (SPOF) sweep across all
        Ports and ICDs using the Stage D multi-commodity OR-Tools GLOP solver.
        """
        cache_key = (round(shock_severity, 2), round(duration_days, 1))
        if not refresh and cache_key in vulnerability_cache:
            return vulnerability_cache[cache_key]
        with graph_lock:
            report = run_n1_vulnerability_sweep(
                registry=registry,
                graph_store=graph_store,
                stage_d=stage_d,
                network_scale=resolved_scale,
                shock_severity=shock_severity,
                duration_days=duration_days,
            )
        vulnerability_cache[cache_key] = report
        return report

    return api


_default_app: FastAPI | None = None


def __getattr__(name: str) -> Any:
    """
    Build the module-level `app` lazily (PEP 562). Creating it at import time meant that
    `backend.app.main` (which imports this module and builds its own app) constructed two apps,
    each loading models, polling FX and opening the same SQLite / vector-index files.
    `uvicorn asci.api.main:app` still works: uvicorn resolves the attribute through getattr.
    """
    global _default_app
    if name == "app":
        if _default_app is None:
            load_local_dotenv()
            _default_app = create_app(os.environ.get("ASCI_DATA_DIR"))
        return _default_app
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
