import type {
  CanonicalEntity,
  DataSourcesResponse,
  DecisionRecord,
  DisruptionEvent,
  DisruptionEventType,
  EvidenceDetail,
  EvidenceProvenanceItem,
  FeedsStatusResponse,
  HealthResponse,
  IngestEventPayload,
  LLMStatusResponse,
  LiveTelemetrySummary,
  MitigateEventPayload,
  MitigateEventResponse,
  NetworkSummaryResponse,
  OperatorTraceEntry,
  PlanResponse,
  PortActivityResponse,
  RoutesResponse,
  GeneratePlanPayload,
  RealizedOutcomePayload,
  RealizedOutcomeResponse,
  RecordDecisionPayload,
  RecordDecisionResponse,
  ReplayIngestResponse,
  TrustTier,
  WhatIfRequest,
  WhatIfResponse,
  ParetoFrontierResponse,
  CopilotAskResponse,
  NetworkVulnerabilityResponse,
} from "../types/asci";

export const API_BASE = (import.meta.env.VITE_API_BASE_URL as string | undefined) ?? "";
// Shared deployment key, sent when the backend sets ASCI_API_KEY. It ships in the bundle, so it gates
// the deployment from drive-by requests; it is not per-user authentication.
const API_KEY = (import.meta.env.VITE_ASCI_API_KEY as string | undefined) ?? "";

export function apiHeaders(extra?: HeadersInit): Record<string, string> {
  return {
    "Content-Type": "application/json",
    ...(API_KEY ? { "X-API-Key": API_KEY } : {}),
    ...Object.fromEntries(new Headers(extra ?? {}).entries()),
  };
}

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  // Spread init first so the merged headers are not overwritten by init.headers.
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: apiHeaders(init?.headers),
  });

  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      const rawText = await res.text();
      try {
        const parsed = JSON.parse(rawText) as {
          detail?: unknown;
          message?: unknown;
          error?: unknown;
        };
        const msg = parsed?.detail ?? parsed?.message ?? parsed?.error;
        if (msg) {
          detail = typeof msg === "string" ? msg : JSON.stringify(msg);
        } else if (rawText.trim()) {
          detail = rawText.trim();
        }
      } catch {
        if (rawText.trim()) {
          detail = rawText.trim();
        }
      }
    } catch {
      // Body stream could not be read; fallback to status code
    }
    throw new Error(detail);
  }
  return (await res.json()) as T;
}

export const asciApi = {
  getPhase8Evaluation: () => requestJson<Phase8Evaluation>("/evaluations/phase8"),
  getAblationReport: (study: number, scale: string) =>
    requestJson<Record<string, unknown>>(`/evaluations/phase8/${study}/${encodeURIComponent(scale)}`),
  getHealth: () => requestJson<HealthResponse>("/health"),

  getLlmStatus: (provider?: string) =>
    requestJson<LLMStatusResponse>(
      provider && provider !== "auto"
        ? `/llm/status?provider=${encodeURIComponent(provider)}`
        : "/llm/status"
    ),

  getRegistry: () => requestJson<CanonicalEntity[]>("/registry"),

  getNetwork: () => requestJson<NetworkSummaryResponse>("/network"),

  listEvents: () => requestJson<DisruptionEvent[]>("/events"),

  ingestEvent: (payload: IngestEventPayload) =>
    requestJson<DisruptionEvent>("/events", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  pollReplayFeeds: (useFallback = true) =>
    requestJson<ReplayIngestResponse>(`/ingest/replay?use_fallback=${useFallback}`, {
      method: "POST",
    }),

  pollLiveFeeds: () =>
    requestJson<ReplayIngestResponse>("/ingest/live", {
      method: "POST",
    }),

  getFeedsStatus: () => requestJson<FeedsStatusResponse>("/feeds/status"),

  getPortActivity: (days = 30) => requestJson<PortActivityResponse>(`/ports/activity?days=${days}`),

  getDataSources: () => requestJson<DataSourcesResponse>("/sources"),

  refreshTelemetry: () =>
    requestJson<LiveTelemetrySummary>("/telemetry/refresh", {
      method: "POST",
    }),

  downloadWorkbook: async (
    planId?: string | null,
    sessionId?: string | null
  ): Promise<{ blob: Blob; filename: string }> => {
    const qs = new URLSearchParams();
    if (planId) qs.set("plan_id", planId);
    if (sessionId) qs.set("session_id", sessionId);
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    const res = await fetch(`/export/workbook${suffix}`);
    if (!res.ok) {
      throw new Error(`Workbook export failed (${res.status})`);
    }
    const disp = res.headers.get("content-disposition") || "";
    const match = /filename="([^"]+)"/i.exec(disp);
    const filename = match?.[1] || `asci_control_tower_report_${planId || "export"}.xlsx`;
    return { blob: await res.blob(), filename };
  },

  findRoutes: (source: string, destination: string) =>
    requestJson<RoutesResponse>(
      `/routes?source=${encodeURIComponent(source)}&destination=${encodeURIComponent(destination)}`
    ),

  generatePlan: (eventId: string, payload: GeneratePlanPayload) =>
    requestJson<PlanResponse>(`/events/${encodeURIComponent(eventId)}/plan`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  mitigateEvent: (eventId: string, payload: MitigateEventPayload = {}) =>
    requestJson<MitigateEventResponse>(`/events/${encodeURIComponent(eventId)}/mitigate`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  reopenEvent: (eventId: string) =>
    requestJson<DisruptionEvent>(`/events/${encodeURIComponent(eventId)}/reopen`, {
      method: "POST",
    }),

  recordDecision: (payload: RecordDecisionPayload) =>
    requestJson<RecordDecisionResponse>("/decisions", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  searchEvidence: (params: {
    q: string;
    entity_id?: string;
    region?: string;
    hazard_type?: DisruptionEventType | "";
    min_trust_tier?: TrustTier | "";
    limit?: number;
  }) => {
    const qs = new URLSearchParams();
    qs.set("q", params.q);
    if (params.entity_id) qs.set("entity_id", params.entity_id);
    if (params.region) qs.set("region", params.region);
    if (params.hazard_type) qs.set("hazard_type", params.hazard_type);
    if (params.min_trust_tier) qs.set("min_trust_tier", params.min_trust_tier);
    qs.set("limit", String(params.limit ?? 8));
    return requestJson<EvidenceProvenanceItem[]>(`/evidence/search?${qs.toString()}`);
  },

  getSessionTraces: (sessionId: string) =>
    requestJson<OperatorTraceEntry[]>(`/traces/${encodeURIComponent(sessionId)}`),

  listDecisions: (planId?: string, limit = 20) => {
    const qs = new URLSearchParams();
    if (planId) qs.set("plan_id", planId);
    qs.set("limit", String(limit));
    return requestJson<DecisionRecord[]>(`/decisions?${qs.toString()}`);
  },

  getEvidenceDetail: (citationId: string) =>
    requestJson<EvidenceDetail>(`/evidence/${encodeURIComponent(citationId)}`),

  recordOutcome: (payload: RealizedOutcomePayload) => {
    const qs = new URLSearchParams();
    qs.set("entity_id", payload.entity_id);
    qs.set("hazard_type", payload.hazard_type);
    qs.set("day_offset", String(payload.day_offset));
    qs.set("observed_teu", String(payload.observed_teu));
    if (payload.vessel_calls !== undefined) qs.set("vessel_calls", String(payload.vessel_calls));
    if (payload.obs_date) qs.set("obs_date", payload.obs_date);
    return requestJson<RealizedOutcomeResponse>(`/outcomes?${qs.toString()}`, {
      method: "POST",
    });
  },

  getOutcomesForEntity: (entityId: string, windowDays = 30) =>
    requestJson<Record<string, unknown>>(
      `/outcomes/${encodeURIComponent(entityId)}?window_days=${windowDays}`
    ),

  runWhatIf: (payload: WhatIfRequest) =>
    requestJson<WhatIfResponse>("/whatif", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  computeParetoFrontier: (payload: {
    event_id?: string | null;
    risk_mode?: "DETERMINISTIC" | "EXPECTED_COST" | "CVAR";
    propagation_tier?: 1 | 2 | 3;
    carbon_prices?: number[];
  } = {}) =>
    requestJson<ParetoFrontierResponse>("/optimize/pareto", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  askCopilot: (payload: {
    question: string;
    enable_llm?: boolean;
    llm_provider?: string | null;
    plan_id?: string | null;
  }) =>
    requestJson<CopilotAskResponse>("/copilot/ask", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  getNetworkVulnerability: (params?: {
    shock_severity?: number;
    duration_days?: number;
    refresh?: boolean;
  }) => {
    const qs = new URLSearchParams();
    if (params?.shock_severity !== undefined) qs.set("shock_severity", String(params.shock_severity));
    if (params?.duration_days !== undefined) qs.set("duration_days", String(params.duration_days));
    if (params?.refresh) qs.set("refresh", "true");
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return requestJson<NetworkVulnerabilityResponse>(`/network/vulnerability${suffix}`);
  },
};

export interface EvaluationStudy {
  study: number;
  network_scale: string;
  completed: boolean;
  targets: Record<string, boolean>;
  summary: Record<string, Record<string, unknown>>;
  adaptive_metrics?: Record<string, {compute_savings: number | null; auroc: number | null; ece: number; targets: Record<string, boolean>}> | null;
  limitations: string[];
  report_sha256: string;
}

export interface Phase8Evaluation {
  phase: number;
  completed: boolean;
  network_scales: string[];
  selected_studies: number[];
  studies: EvaluationStudy[];
}

