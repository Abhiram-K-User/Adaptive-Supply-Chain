import { useMemo, useState } from "react";
import {
  AlertTriangle,
  ArrowRight,
  Boxes,
  Building2,
  CheckCircle2,
  Clock,
  Cpu,
  Layers,
  Loader2,
  MapPin,
  Play,
  Radio,
  RefreshCw,
  ShieldCheck,
  TrendingUp,
  XCircle,
} from "lucide-react";
import { CorridorMap } from "../components/CorridorMap";
import { DonutChart, TrendAreaChart } from "../components/charts/Charts";
import { KpiCard } from "../components/common/KpiCard";
import { PipelineStepper } from "../components/common/PipelineStepper";
import type {
  ActiveWorkspaceTab,
  CanonicalEntity,
  ControllerMode,
  DataSourcesResponse,
  DisruptionEvent,
  FeedsStatusResponse,
  HealthResponse,
  LLMStatusResponse,
  NetworkEdgeSummary,
  PlanResponse,
  PortActivityResponse,
} from "../types/asci";

interface OverviewPageProps {
  entities: CanonicalEntity[];
  baseEdges: NetworkEdgeSummary[];
  events?: DisruptionEvent[];
  planResponse: PlanResponse | null;
  feedsStatus: FeedsStatusResponse | null;
  portActivity?: PortActivityResponse | null;
  health?: HealthResponse | null;
  llmStatus?: LLMStatusResponse | null;
  dataSources?: DataSourcesResponse | null;
  controllerMode?: ControllerMode;
  statusBanner: { message: string; kind: "info" | "ok" | "err" };
  onOpenTab: (tab: ActiveWorkspaceTab) => void;
  onRunOptimization?: () => void;
  onMitigateEvent?: (
    eventId: string,
    planId?: string | null,
    sessionId?: string | null
  ) => void;
  onSelectNode?: (nodeId: string) => void;
  busy: boolean;
  mitigatingEventId?: string | null;
}

export function OverviewPage({
  entities,
  baseEdges,
  events = [],
  planResponse,
  feedsStatus,
  portActivity = null,
  health = null,
  llmStatus = null,
  dataSources = null,
  controllerMode = "learned_mlp",
  statusBanner,
  onOpenTab,
  onRunOptimization,
  onMitigateEvent,
  onSelectNode,
  busy,
  mitigatingEventId = null,
}: OverviewPageProps) {
  const [dateRange, setDateRange] = useState<"today" | "7d" | "30d">("7d");
  const [activeBottomTab, setActiveBottomTab] = useState<
    "diversions" | "plants" | "briefing" | "verifier"
  >("diversions");

  const plan = planResponse?.plan ?? null;
  const verif = planResponse?.verification ?? null;
  const dash = planResponse?.dashboard ?? null;
  const briefing = dash?.executive_briefing ?? null;

  const entityNames = useMemo(() => {
    const map = new Map<string, string>();
    for (const ent of entities) {
      map.set(ent.id, ent.name);
    }
    return map;
  }, [entities]);

  // Mode split comes only from a solved plan; with no plan there is nothing to show.
  const railPct = Math.round((plan?.mode_split?.INTERMODAL_RAIL ?? 0) * 100);
  const roadPct = Math.round((plan?.mode_split?.ROAD ?? 0) * 100);

  const modeSegments = plan
    ? [
        { label: "Intermodal Rail", value: railPct, color: "#56661A" },
        { label: "Road Freight", value: roadPct, color: "#2F7A4D" },
      ]
    : [{ label: "No plan yet", value: 100, color: "#D9D4C7" }];

  const allocations = [...(plan?.allocations ?? [])].sort(
    (a, b) => b.flow_teu - a.flow_teu
  );

  const totalAllocatedTeu = useMemo(
    () => allocations.reduce((sum, a) => sum + a.flow_teu, 0),
    [allocations]
  );
  const totalPlantDemandTeu = useMemo(
    () =>
      entities
        .filter((e) => e.entity_type === "PLANT")
        .reduce((sum, e) => sum + (e.daily_demand_teu ?? 0), 0),
    [entities]
  );
  const unmetTeu = plan?.unmet_demand_teu ?? 0;
  const demandBase = totalPlantDemandTeu > 0 ? totalPlantDemandTeu : Math.max(1, totalAllocatedTeu);
  const conservationPct = Math.max(0, Math.min(100, ((demandBase - unmetTeu) / demandBase) * 100));

  const rangeDays = dateRange === "today" ? 1 : dateRange === "7d" ? 7 : 30;
  const dateRangeLabel =
    dateRange === "today"
      ? "Today (24h)"
      : dateRange === "30d"
      ? "30-Day Window"
      : "7-Day Window";

  const activeEvents = events.filter((e) => e.status === "NEW" || e.status === "UPDATED");
  const mitigatedEvents = events.filter((e) => e.status === "MITIGATED");

  const windowEvents = useMemo(() => {
    const cutoffMs = Date.now() - rangeDays * 86_400_000;
    return events.filter((ev) => {
      const ts = Date.parse(ev.timestamp);
      return Number.isNaN(ts) || ts >= cutoffMs;
    });
  }, [events, rangeDays]);

  const windowActiveEvents = windowEvents.filter(
    (e) => e.status === "NEW" || e.status === "UPDATED"
  );
  const windowMitigatedEvents = windowEvents.filter((e) => e.status === "MITIGATED");

  const plannedEvent = planResponse
    ? events.find((e) => e.event_id === planResponse.event_id) ?? null
    : null;
  const canApplyPlanned =
    Boolean(plannedEvent && plannedEvent.status !== "MITIGATED" && plan);

  const gatewayPorts = entities.filter((e) => e.entity_type === "PORT");
  const operationalPortRatio = useMemo(() => {
    if (gatewayPorts.length === 0) return 100;
    const planNodes = dash?.geospatial_network?.nodes ?? [];
    const avgMult =
      gatewayPorts.reduce((sum, p) => {
        const isActiveDisrupted = activeEvents.some((ev) => ev.primary_entity_id === p.id);
        const isMitigated = mitigatedEvents.some((ev) => ev.primary_entity_id === p.id);
        if (!isActiveDisrupted && isMitigated) return sum + 1.0;
        const matched = planNodes.find((n) => n.data.id === p.id);
        return sum + (matched?.data.capacity_multiplier ?? 1.0);
      }, 0) / gatewayPorts.length;
    return Math.round(avgMult * 1000) / 10;
  }, [gatewayPorts, dash?.geospatial_network?.nodes, activeEvents, mitigatedEvents]);

  const allChecks = [
    ...(verif?.l1_checks ?? []),
    ...(verif?.l2_checks ?? []),
    ...(verif?.l3_checks ?? []),
  ];

  // Measured activity: IMF PortWatch daily port calls summed over every network port,
  // against the 90-day mean recorded when the network was built.
  const trendData = useMemo(() => {
    const daily = portActivity?.network_daily ?? [];
    const window = dateRange === "30d" ? 30 : 7;
    return daily.slice(-window).map((d) => ({
      label: d.date.slice(5),
      seriesA: d.baseline,
      seriesB: d.calls,
    }));
  }, [portActivity, dateRange]);
  const latestCalls = trendData.length ? trendData[trendData.length - 1] : null;

  const plannedDailyTeu = Math.round(totalAllocatedTeu);
  const plannedRailTeu = Math.round(plannedDailyTeu * (railPct / 100));

  return (
    <div className="space-y-4">
      {/* Toolbar: reporting window and last sync */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="inline-flex rounded-full border border-paper-line bg-paper-card p-1 text-[12.5px] shadow-xs">
          {(["today", "7d", "30d"] as const).map((range) => (
            <button
              key={range}
              type="button"
              onClick={() => setDateRange(range)}
              className={`rounded-full px-3.5 py-1 transition ${
                dateRange === range
                  ? "bg-ink-primary font-semibold text-paper-card"
                  : "text-ink-secondary hover:text-ink-primary"
              }`}
            >
              {range === "today" ? "Today" : range === "7d" ? "7 days" : "30 days"}
            </button>
          ))}
        </div>
        <div className="flex items-center gap-2 font-mono text-[11px] text-ink-muted">
          <Clock className="h-3.5 w-3.5" />
          {feedsStatus?.last_polled_at
            ? `feeds synced ${new Date(feedsStatus.last_polled_at).toLocaleTimeString()}`
            : "feeds not synced in this session"}
        </div>
      </div>

      {/* Data Provenance & Live Engine Strip */}
      <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2 lg:grid-cols-4">
        <div className="rounded-xl border border-paper-line bg-paper-card px-3.5 py-2.5">
          <div className="flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-wider text-ink-muted">
            <Layers className="h-3.5 w-3.5 text-olive-600" />
            Network &amp; Citations
          </div>
          <div className="mt-0.5 text-[12.5px] font-semibold text-ink-primary">
            {health?.network_scale ?? "v2_india"} · {entities.length} nodes / {baseEdges.length} links
          </div>
          <div className="text-[11px] text-ink-muted">
            {dataSources?.citations ? Object.keys(dataSources.citations).length : 21} cited public sources
          </div>
        </div>

        <div className="rounded-xl border border-paper-line bg-paper-card px-3.5 py-2.5">
          <div className="flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-wider text-ink-muted">
            <Radio className="h-3.5 w-3.5 text-moss" />
            Live Feeds (Zero Fallback)
          </div>
          <div className="mt-0.5 text-[12.5px] font-semibold text-ink-primary">
            PortWatch · GDACS · Open-Meteo · RSS
          </div>
          <div className="text-[11px] text-ink-muted">
            {feedsStatus?.last_polled_at
              ? `Synced ${new Date(feedsStatus.last_polled_at).toLocaleTimeString()}`
              : "Click Sync feeds to poll live APIs"}
          </div>
        </div>

        <div className="rounded-xl border border-paper-line bg-paper-card px-3.5 py-2.5">
          <div className="flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-wider text-ink-muted">
            <Cpu className="h-3.5 w-3.5 text-olive-600" />
            Agentic RAG &amp; LLM
          </div>
          <div className="mt-0.5 text-[12.5px] font-semibold text-ink-primary">
            {llmStatus?.configured
              ? `${llmStatus.active_provider.toUpperCase()} (${llmStatus.model})`
              : "deterministic-offline"}
          </div>
          <div className="text-[11px] text-ink-muted">
            Controller: {controllerMode}
          </div>
        </div>

        <div className="rounded-xl border border-paper-line bg-paper-card px-3.5 py-2.5">
          <div className="flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-wider text-ink-muted">
            <ShieldCheck className="h-3.5 w-3.5 text-moss" />
            Optimizer &amp; Gate
          </div>
          <div className="mt-0.5 text-[12.5px] font-semibold text-ink-primary">
            OR-Tools GLOP + SciPy HiGHS
          </div>
          <div className="text-[11px] text-ink-muted">
            Dual-solver parity + L1–L3 citation gate
          </div>
        </div>
      </div>

      <PipelineStepper planResponse={planResponse} busy={busy} />

      {/* Status line */}
      <div
        className={`flex flex-wrap items-center justify-between gap-3 rounded-xl border px-4 py-2.5 text-[13px] ${
          statusBanner.kind === "ok"
            ? "border-moss/30 bg-moss-soft text-ink-primary"
            : statusBanner.kind === "err"
            ? "border-brick/30 bg-brick-soft text-ink-primary"
            : "border-paper-line bg-paper-card text-ink-primary"
        }`}
      >
        <div className="flex min-w-0 items-center gap-2.5">
          {statusBanner.kind === "ok" && <CheckCircle2 className="h-4 w-4 shrink-0 text-moss" />}
          {statusBanner.kind === "err" && <XCircle className="h-4 w-4 shrink-0 text-brick" />}
          {statusBanner.kind === "info" &&
            (busy ? (
              <Loader2 className="h-4 w-4 shrink-0 animate-spin text-olive-600" />
            ) : (
              <Radio className="h-4 w-4 shrink-0 text-ink-muted" />
            ))}
          <span className="truncate">{statusBanner.message}</span>
        </div>

        {canApplyPlanned && onMitigateEvent && plannedEvent && plan && (
          <button
            type="button"
            disabled={busy}
            onClick={() =>
              onMitigateEvent(plannedEvent.event_id, plan.plan_id, planResponse?.session_id ?? null)
            }
            className="btn-lime shrink-0 !py-1.5 text-[12.5px]"
          >
            {mitigatingEventId === plannedEvent.event_id ? (
              <>
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
                Recalculating routes…
              </>
            ) : (
              <>
                <ShieldCheck className="h-3.5 w-3.5" />
                Apply plan to {plannedEvent.primary_entity_id}
              </>
            )}
          </button>
        )}
      </div>

      {/* 2. Structured Neutral KPI Cards */}
      <div className="grid grid-cols-2 gap-3.5 sm:grid-cols-4">
        <KpiCard
          title="Planned Daily Flow"
          value={plan ? plannedDailyTeu.toLocaleString() : "—"}
          unit="TEU/d"
          comparison={
            plan
              ? `${allocations.length} routes`
              : `${entities.filter((e) => e.entity_type === "PLANT").length} plants · ${Math.round(totalPlantDemandTeu).toLocaleString()} TEU/d demand`
          }
          status="info"
          trend="neutral"
          subtitle={plannedEvent ? `Plan for ${plannedEvent.primary_entity_id}` : "No plan solved yet"}
        />

        <KpiCard
          title="Demand Met"
          value={plan ? `${conservationPct.toFixed(1)}%` : "—"}
          comparison={plan ? `${unmetTeu.toFixed(1)} TEU/d unmet` : "Run a plan to measure"}
          status={!plan ? "neutral" : unmetTeu <= 0.01 ? "healthy" : "critical"}
          trend={!plan ? "neutral" : unmetTeu <= 0.01 ? "up" : "down"}
          subtitle={verif?.passed ? "Dual-solver verified" : "Awaiting verification"}
        />

        <KpiCard
          title="Port Calls (PortWatch)"
          value={latestCalls ? Math.round(latestCalls.seriesB).toLocaleString() : "—"}
          unit="calls/d"
          comparison={
            latestCalls
              ? `${latestCalls.seriesB >= latestCalls.seriesA ? "+" : ""}${Math.round(
                  ((latestCalls.seriesB - latestCalls.seriesA) / Math.max(1, latestCalls.seriesA)) * 100
                )}% vs 90-day mean`
              : portActivity?.error ?? "Loading IMF PortWatch…"
          }
          status={!latestCalls ? "neutral" : latestCalls.seriesB >= latestCalls.seriesA * 0.8 ? "healthy" : "warning"}
          trend="neutral"
          subtitle={latestCalls ? `All ${entities.filter((e) => e.entity_type === "PORT").length} ports · ${latestCalls.label}` : "Measured AIS vessel calls"}
        />

        <KpiCard
          title={`Disruptions (${dateRange === "today" ? "Today" : `${rangeDays}d`})`}
          value={`${windowActiveEvents.length} Active`}
          comparison={`${windowMitigatedEvents.length} Mitigated · ${operationalPortRatio}% Port Cap`}
          status={windowActiveEvents.length === 0 ? "healthy" : "warning"}
          trend={windowActiveEvents.length === 0 ? "up" : "down"}
          subtitle={`${windowEvents.length} incidents in ${dateRangeLabel}`}
        />
      </div>

      {/* 3. Main Operational Layout (Map & Analytics Grid) */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        {/* Left 2 Cols: Multimodal Flow Map */}
        <div className="lg:col-span-2 overflow-hidden rounded-md border border-light-border bg-light-surface shadow-sm dark:border-dark-border dark:bg-dark-surface dark:shadow-dark-card">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-light-border px-4 py-3 bg-light-elevated dark:border-dark-border dark:bg-dark-surface">
            <div className="flex items-center gap-2">
              <div className="flex h-7 w-7 items-center justify-center rounded-lg bg-google-blue/10 text-google-blue dark:bg-google-blue/20 dark:text-google-blue">
                <Layers className="h-4 w-4" />
              </div>
              <div>
                <h3 className="text-xs font-bold uppercase tracking-wider text-light-text-primary dark:text-dark-text-primary">
                  Live Multimodal Corridor Flow Map
                </h3>
                <p className="text-[11px] text-light-text-muted dark:text-dark-text-muted">
                  Interactive Cytoscape topology &amp; Leaflet GIS spatial routes
                </p>
              </div>
            </div>

            <button
              type="button"
              onClick={() => onOpenTab("network")}
              className="text-xs font-semibold text-google-blue hover:underline transition"
            >
              Network Explorer &rarr;
            </button>
          </div>

          <div className="p-3 bg-light-bg/50 dark:bg-dark-bg/60">
            <CorridorMap
              entities={entities}
              baseEdges={baseEdges}
              planNodes={dash?.geospatial_network?.nodes ?? []}
              planEdges={dash?.geospatial_network?.edges ?? []}
              events={events}
              onSelectNode={onSelectNode}
            />
          </div>
        </div>

        {/* Right Col: Segmented Mode Split Donut & Port Watch */}
        <div className="relative overflow-hidden rounded-md border border-light-border bg-light-surface p-4 shadow-sm dark:border-dark-border dark:bg-dark-surface dark:shadow-dark-card flex flex-col justify-between">
          <div>
            <div className="border-b border-light-border pb-2.5 dark:border-dark-border">
              <h3 className="text-xs font-bold uppercase tracking-wider text-light-text-primary dark:text-dark-text-primary">
                Multi-Commodity Mode Split
              </h3>
              <p className="text-[11px] text-light-text-muted dark:text-dark-text-muted">
                Diverted freight volume distribution
              </p>
            </div>

            <div className="mt-4 flex justify-center">
              <DonutChart
                segments={modeSegments}
                centerLabel="Allocated"
                centerValue={`${railPct}% Rail`}
                size={140}
              />
            </div>
          </div>

          <div className="mt-4 rounded border border-google-blue/30 bg-google-blue/5 p-3 text-xs text-light-text-primary dark:border-google-blue/40 dark:bg-google-blue/10 dark:text-dark-text-primary">
            {plan ? (
              <>
                <span className="font-bold text-google-blue">Current plan: </span>
                {railPct}% of planned TEU ({plannedRailTeu.toLocaleString()} TEU/d) moves port-to-ICD by rail;
                the rest goes by road.
              </>
            ) : (
              <>No plan solved yet. Sync feeds or pick an event to plan.</>
            )}
          </div>
        </div>
      </div>

      {/* 4. Dual Curve Glowing Trend Chart */}
      <div className="rounded-md border border-light-border bg-light-surface p-4 shadow-sm dark:border-dark-border dark:bg-dark-surface dark:shadow-dark-card">
        <div className="flex items-center justify-between border-b border-light-border pb-3 dark:border-dark-border">
          <div>
            <h3 className="text-xs font-bold uppercase tracking-wider text-light-text-primary dark:text-dark-text-primary">
              Daily port calls across the network ({dateRange === "30d" ? "last 30 days" : "last 7 days"})
            </h3>
            <p className="text-[11px] text-light-text-muted dark:text-dark-text-muted">
              Measured AIS vessel calls (IMF PortWatch) at all network ports against their 90-day mean.
              PortWatch publishes with a few days&apos; lag.
            </p>
          </div>
          <button
            type="button"
            onClick={() => onOpenTab("forecasting")}
            className="text-xs font-semibold text-google-blue hover:underline"
          >
            Predictive Forecasts &rarr;
          </button>
        </div>

        <div className="mt-3">
          {trendData.length > 1 ? (
            <TrendAreaChart
              data={trendData}
              seriesAName="90-day mean"
              seriesBName="Observed port calls"
              height={200}
              unit="calls"
            />
          ) : (
            <div className="flex h-[200px] items-center justify-center text-[12.5px] text-ink-muted">
              {portActivity?.error
                ? `IMF PortWatch unavailable: ${portActivity.error}`
                : "Loading IMF PortWatch port activity…"}
            </div>
          )}
        </div>
      </div>

      {/* 5. Deep Tabs: Diversion Allocations, Plant Risk, AI Briefing, Math Verifier */}
      <div className="overflow-hidden rounded-md border border-light-border bg-light-surface shadow-sm dark:border-dark-border dark:bg-dark-surface dark:shadow-dark-card">
        <div className="flex flex-wrap items-center justify-between border-b border-light-border px-4 py-2.5 bg-light-elevated dark:border-dark-border dark:bg-dark-surface">
          <div className="flex gap-2">
            <button
              type="button"
              onClick={() => setActiveBottomTab("diversions")}
              className={`rounded px-3 py-1.5 text-xs font-semibold transition ${
                activeBottomTab === "diversions"
                  ? "bg-white text-light-text-primary shadow-xs border border-light-border dark:bg-dark-elevated dark:text-dark-text-primary dark:border-dark-border"
                  : "text-light-text-muted hover:text-light-text-primary dark:text-dark-text-muted dark:hover:text-dark-text-primary"
              }`}
            >
              Commodity Diversions ({allocations.length})
            </button>
            <button
              type="button"
              onClick={() => setActiveBottomTab("plants")}
              className={`rounded px-3 py-1.5 text-xs font-semibold transition ${
                activeBottomTab === "plants"
                  ? "bg-white text-light-text-primary shadow-xs border border-light-border dark:bg-dark-elevated dark:text-dark-text-primary dark:border-dark-border"
                  : "text-light-text-muted hover:text-light-text-primary dark:text-dark-text-muted dark:hover:text-dark-text-primary"
              }`}
            >
              Plant Line-Stop Risk ({dash?.line_stop_forecast?.length ?? 0})
            </button>
            <button
              type="button"
              onClick={() => setActiveBottomTab("briefing")}
              className={`rounded px-3 py-1.5 text-xs font-semibold transition ${
                activeBottomTab === "briefing"
                  ? "bg-white text-light-text-primary shadow-xs border border-light-border dark:bg-dark-elevated dark:text-dark-text-primary dark:border-dark-border"
                  : "text-light-text-muted hover:text-light-text-primary dark:text-dark-text-muted dark:hover:text-dark-text-primary"
              }`}
            >
              RAG Operational Briefing
            </button>
            <button
              type="button"
              onClick={() => setActiveBottomTab("verifier")}
              className={`rounded px-3 py-1.5 text-xs font-semibold transition ${
                activeBottomTab === "verifier"
                  ? "bg-white text-light-text-primary shadow-xs border border-light-border dark:bg-dark-elevated dark:text-dark-text-primary dark:border-dark-border"
                  : "text-light-text-muted hover:text-light-text-primary dark:text-dark-text-muted dark:hover:text-dark-text-primary"
              }`}
            >
              L1–L3 Math Checks ({allChecks.length})
            </button>
          </div>

          {plan && (
            <span className="font-mono text-[10px] text-light-text-muted dark:text-dark-text-muted">
              Plan ID: {plan.plan_id}
            </span>
          )}
        </div>

        <div className="p-4">
          {activeBottomTab === "diversions" && (
            <div className="space-y-3">
              {plan?.summary && (
                <div className="rounded border border-google-blue/30 bg-google-blue/5 p-3 text-xs text-light-text-primary dark:border-google-blue/40 dark:bg-google-blue/10 dark:text-dark-text-primary">
                  <span className="font-bold text-google-blue">Solver Summary: </span>
                  {plan.summary}
                </div>
              )}

              {allocations.length === 0 ? (
                <div className="py-8 text-center text-xs text-light-text-muted dark:text-dark-text-muted">
                  Select any incident or run optimization to inspect diverted routes.
                </div>
              ) : (
                <div className="overflow-x-auto max-h-[300px]">
                  <table className="w-full border-collapse text-left text-xs">
                    <thead>
                      <tr className="border-b border-light-border text-[10px] font-bold uppercase tracking-wider text-light-text-muted dark:border-dark-border dark:text-dark-text-muted">
                        <th className="py-2 pr-3">Route Path</th>
                        <th className="py-2 pr-3">Commodity</th>
                        <th className="py-2 pr-3">Mode</th>
                        <th className="py-2 pr-3 text-right">
                          Flow (TEU/d)
                        </th>
                        <th className="py-2 text-right">
                          Cost (per day)
                        </th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-light-border dark:divide-dark-border">
                      {allocations.slice(0, 10).map((alloc, idx) => {
                        const readable = alloc.path
                          .map((id) => entityNames.get(id) ?? id)
                          .join(" -> ");
                        const isRail = alloc.mode.includes("RAIL");
                        return (
                          <tr
                            key={idx}
                            className="hover:bg-light-elevated dark:hover:bg-dark-elevated transition"
                          >
                            <td className="py-2.5 pr-3 font-semibold text-light-text-primary dark:text-dark-text-primary">
                              <div>{readable}</div>
                              <div className="font-mono text-[10px] text-light-text-muted dark:text-dark-text-muted">
                                {alloc.origin_id} &rarr; {alloc.destination_id}
                              </div>
                            </td>
                            <td className="py-2.5 pr-3 font-mono text-[11px] text-light-text-secondary dark:text-dark-text-secondary">
                              {alloc.commodity}
                            </td>
                            <td className="py-2.5 pr-3">
                              <span
                                className={`rounded px-1.5 py-0.5 text-[10px] font-bold ${
                                  isRail
                                    ? "bg-google-blue/10 text-google-blue dark:bg-google-blue/20 dark:text-google-blue"
                                    : "bg-slate-100 text-slate-800 dark:bg-dark-elevated dark:text-slate-200"
                                }`}
                              >
                                {alloc.mode}
                              </span>
                            </td>
                            <td className="py-2.5 pr-3 text-right font-mono font-bold text-light-text-primary dark:text-dark-text-primary">
                              {(alloc.flow_teu).toLocaleString(undefined, {
                                maximumFractionDigits: 1,
                              })}
                            </td>
                            <td className="py-2.5 text-right font-mono text-light-text-secondary dark:text-dark-text-secondary">
                              ${Math.round(alloc.total_cost).toLocaleString()}
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          )}

          {activeBottomTab === "plants" && (
            <div className="overflow-x-auto">
              <table className="w-full border-collapse text-left text-xs">
                <thead>
                  <tr className="border-b border-light-border text-[10px] font-bold uppercase tracking-wider text-light-text-muted dark:border-dark-border dark:text-dark-text-muted">
                    <th className="py-2.5 px-3">Assembly Plant</th>
                    <th className="py-2.5 px-3 text-right">Cover (d)</th>
                    <th className="py-2.5 px-3 text-right">Delay (d)</th>
                    <th className="py-2.5 px-3 text-right">TTLS Margin</th>
                    <th className="py-2.5 px-3 text-center">Line-Stop Risk</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-light-border dark:divide-dark-border">
                  {(dash?.line_stop_forecast ?? []).map((row) => {
                    const pct = Math.round(row.line_stop_risk * 100);
                    const isCrit = pct >= 50 || row.critical;
                    return (
                      <tr
                        key={row.plant_id}
                        className="hover:bg-light-elevated dark:hover:bg-dark-elevated transition"
                      >
                        <td className="py-2.5 px-3 font-semibold text-light-text-primary dark:text-dark-text-primary">
                          <div>{row.plant_name}</div>
                          <div className="font-mono text-[10px] text-light-text-muted dark:text-dark-text-muted">
                            {row.plant_id}
                          </div>
                        </td>
                        <td className="py-2.5 px-3 text-right font-mono text-light-text-secondary dark:text-dark-text-secondary">
                          {row.days_of_cover.toFixed(1)}d
                        </td>
                        <td className="py-2.5 px-3 text-right font-mono text-light-text-muted dark:text-dark-text-muted">
                          +{row.expected_delay_days.toFixed(1)}d
                        </td>
                        <td className="py-2.5 px-3 text-right font-mono font-bold text-light-text-primary dark:text-dark-text-primary">
                          {row.time_to_line_stop_days.toFixed(1)}d
                        </td>
                        <td className="py-2.5 px-3 text-center">
                          <span
                            className={`rounded-full px-2 py-0.5 font-mono text-[10px] font-bold ${
                              isCrit
                                ? "bg-rose-100 text-rose-800 dark:bg-rose-950/60 dark:text-rose-300"
                                : pct >= 25
                                ? "bg-amber-100 text-amber-800 dark:bg-amber-950/60 dark:text-amber-300"
                                : "bg-emerald-100 text-emerald-800 dark:bg-emerald-950/60 dark:text-emerald-300"
                            }`}
                          >
                            {pct}%{isCrit ? " CRITICAL" : ""}
                          </span>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}

          {activeBottomTab === "briefing" && (
            <div>
              {briefing ? (
                <div className="space-y-3">
                  <div className="rounded-md border border-google-blue/30 bg-google-blue/5 p-3.5 dark:border-google-blue/40 dark:bg-google-blue/10">
                    <h4 className="text-xs font-bold text-google-blue dark:text-google-blue">
                      {briefing.headline}
                    </h4>
                    <p className="mt-1 text-xs text-light-text-secondary dark:text-dark-text-secondary leading-relaxed">
                      {briefing.executive_summary}
                    </p>
                  </div>

                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
                    <div>
                      <h5 className="font-bold text-light-text-primary dark:text-dark-text-primary mb-1">
                        Key Mitigating Actions
                      </h5>
                      <ul className="space-y-1">
                        {briefing.key_actions.map((act, i) => (
                          <li
                            key={i}
                            className="flex items-start gap-1.5 text-light-text-secondary dark:text-dark-text-secondary"
                          >
                            <CheckCircle2 className="h-3.5 w-3.5 text-google-green mt-0.5 shrink-0" />
                            <span>{act}</span>
                          </li>
                        ))}
                      </ul>
                    </div>

                    <div>
                      <h5 className="font-bold text-light-text-primary dark:text-dark-text-primary mb-1">
                        Line-Stop Watchouts
                      </h5>
                      <ul className="space-y-1">
                        {briefing.line_stop_watchouts.map((wo, i) => (
                          <li
                            key={i}
                            className="flex items-start gap-1.5 text-rose-800 dark:text-rose-300"
                          >
                            <AlertTriangle className="h-3.5 w-3.5 text-google-red mt-0.5 shrink-0" />
                            <span>{wo}</span>
                          </li>
                        ))}
                      </ul>
                    </div>
                  </div>
                </div>
              ) : (
                <div className="py-6 text-center text-xs text-light-text-muted dark:text-dark-text-muted">
                  Optimize a scenario to view AI executive briefing and actions.
                </div>
              )}
            </div>
          )}

          {activeBottomTab === "verifier" && (
            <div className="space-y-2">
              {allChecks.map((chk, i) => (
                <div
                  key={i}
                  className="flex items-start justify-between rounded border border-light-border bg-light-elevated p-2.5 text-xs dark:border-dark-border dark:bg-dark-surface"
                >
                  <div>
                    <div className="font-bold text-light-text-primary dark:text-dark-text-primary">
                      <span className="font-mono text-google-blue dark:text-google-blue">
                        {chk.layer}
                      </span>
                      : {chk.check_name}
                    </div>
                    <div className="mt-0.5 text-[11px] text-light-text-muted dark:text-dark-text-muted">
                      {chk.details}
                    </div>
                  </div>
                  <span
                    className={`rounded-full px-2 py-0.5 font-mono text-[10px] font-bold ${
                      chk.verdict === "PASS"
                        ? "bg-emerald-100 text-emerald-800 dark:bg-emerald-950/60 dark:text-emerald-300"
                        : "bg-rose-100 text-rose-800 dark:bg-rose-950/60 dark:text-rose-300"
                    }`}
                  >
                    {chk.verdict}
                  </span>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

