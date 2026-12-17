import { useCallback, useEffect, useRef, useState } from "react";
import { AnimatePresence, MotionConfig, motion } from "framer-motion";
import { motionPreset } from "./theme";
import { asciApi } from "./api/client";
import { TopNavbar } from "./components/layout/TopNavbar";
import { PAGE_META, PageHeader } from "./components/layout/PageHeader";
import { GlobalSearchModal } from "./components/layout/GlobalSearchModal";
import { CopilotDrawer } from "./components/layout/CopilotDrawer";
import { NodeDetailDrawer } from "./components/layout/NodeDetailDrawer";
import { NotificationDrawer } from "./components/layout/NotificationDrawer";
import { OverviewPage } from "./pages/OverviewPage";
import { NetworkView } from "./components/NetworkView";
import { ForecastingView } from "./components/ForecastingView";
import { RiskView } from "./components/RiskView";
import { OptimizationView } from "./components/OptimizationView";
import { AnalyticsView } from "./components/AnalyticsView";
import { RoutePlannerView } from "./components/RoutePlannerView";

import type {
  ActiveWorkspaceTab,
  CanonicalEntity,
  DataSourcesResponse,
  DisruptionEvent,
  FeedsStatusResponse,
  HealthResponse,
  LLMStatusResponse,
  NetworkEdgeSummary,
  PlannerControlsState,
  PlanResponse,
  PortActivityResponse,
} from "./types/asci";

export function App() {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [llmStatus, setLlmStatus] = useState<LLMStatusResponse | null>(null);
  const [entities, setEntities] = useState<CanonicalEntity[]>([]);
  const [baseEdges, setBaseEdges] = useState<NetworkEdgeSummary[]>([]);
  const [events, setEvents] = useState<DisruptionEvent[]>([]);
  const [feedsStatus, setFeedsStatus] = useState<FeedsStatusResponse | null>(null);
  const [selectedEventId, setSelectedEventId] = useState<string | null>(null);
  const [planResponse, setPlanResponse] = useState<PlanResponse | null>(null);
  const [portActivity, setPortActivity] = useState<PortActivityResponse | null>(null);
  const [dataSources, setDataSources] = useState<DataSourcesResponse | null>(null);

  const [activeTab, setActiveTabState] = useState<ActiveWorkspaceTab>(tabFromLocation);
  // Each section is a history entry (?tab=…), so browser back/forward and shared links work.
  const activeTabRef = useRef(activeTab);
  activeTabRef.current = activeTab;
  const setActiveTab = useCallback((tab: ActiveWorkspaceTab) => {
    if (activeTabRef.current === tab) return;
    const url = new URL(window.location.href);
    url.searchParams.set("tab", tab);
    if (tab !== "routes") {
      url.searchParams.delete("from");
      url.searchParams.delete("to");
    }
    window.history.pushState({ tab }, "", url);
    window.scrollTo({ top: 0, behavior: "instant" as ScrollBehavior });
    setActiveTabState(tab);
  }, []);
  useEffect(() => {
    const onPop = () => setActiveTabState(tabFromLocation());
    window.addEventListener("popstate", onPop);
    return () => window.removeEventListener("popstate", onPop);
  }, []);
  const [searchOpen, setSearchOpen] = useState(false);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setSearchOpen((open) => !open);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
  const [notificationsOpen, setNotificationsOpen] = useState(false);
  const [copilotOpen, setCopilotOpen] = useState(false);
  const [inspectedNodeId, setInspectedNodeId] = useState<string | null>(null);

  const [busy, setBusy] = useState(false);
  const [mitigatingEventId, setMitigatingEventId] = useState<string | null>(null);
  const pauseMs = (ms: number) =>
    new Promise<void>((resolve) => window.setTimeout(resolve, ms));
  const [plannerComments, setPlannerComments] = useState(
    "Approved in ASCI Control Tower React Console"
  );
  const [statusBanner, setStatusBanner] = useState<{
    message: string;
    kind: "info" | "ok" | "err";
  }>({
    message: "Connecting to the backend…",
    kind: "info",
  });

  const [controls, setControls] = useState<PlannerControlsState>({
    headline: "",
    rawText: "",
    trustTier: "TIER_B",
    affectedEntityIds: [],
    riskMode: "CVAR",
    propagationTier: 2,
    scenarioSamplingMode: "monte_carlo",
    scenarioCount: 15,
    solverType: "OR_TOOLS",
    controllerMode: "learned_mlp",
    kHop: 2,
    lambdaBudget: 0.05,
    enableLlm: true,
    llmProvider: "auto",
  });

  const updateControls = (patch: Partial<PlannerControlsState>) => {
    setControls((prev) => ({ ...prev, ...patch }));
  };

  const pickTopActiveEvent = useCallback((list: DisruptionEvent[]) => {
    const active = list.filter(
      (e) => e.status === "NEW" || e.status === "UPDATED"
    );
    const pool = active.length > 0 ? active : list;
    if (pool.length === 0) return null;
    return [...pool].sort(
      (a, b) => b.severity * b.confidence - a.severity * a.confidence
    )[0];
  }, []);

  const refreshEvents = useCallback(async () => {
    const list = await asciApi.listEvents();
    setEvents(list);
    return list;
  }, []);

  // Only the latest plan request may update state; older responses arriving late are dropped so the
  // selected event and the displayed plan (and thus the "Approve" target) never get out of sync.
  const planRequestSeq = useRef(0);
  const lastGoodPlan = useRef<PlanResponse | null>(null);

  const runPlanForEvent = useCallback(
    async (eventId: string, overrideControls?: PlannerControlsState) => {
      const cfg = overrideControls ?? controls;
      const requestId = ++planRequestSeq.current;
      const isLatest = () => requestId === planRequestSeq.current;
      setSelectedEventId(eventId);
      setBusy(true);
      setStatusBanner({
        message: `Running Stage B->E optimization & RAG briefing for ${eventId}...`,
        kind: "info",
      });
      try {
        const sessionId = `SESS_${crypto.randomUUID().replace(/-/g, "")}`;
        setPlanResponse({ session_id: sessionId, event_id: eventId, status: "PERCEIVED",
          plan: null, verification: null, dashboard: null, compute_cost: 0, step_count: 0 });
        const res = await asciApi.generatePlan(eventId, {
          session_id: sessionId,
          lambda_cost_budget: cfg.lambdaBudget,
          k_hop_neighborhood: cfg.kHop,
          risk_mode: cfg.riskMode,
          propagation_tier: cfg.propagationTier,
          scenario_sampling_mode: cfg.scenarioSamplingMode,
          scenario_count: cfg.scenarioCount,
          solver_type: cfg.solverType,
          controller_mode: cfg.controllerMode,
          enable_llm: cfg.enableLlm,
          llm_provider: cfg.llmProvider,
        });
        if (!isLatest()) return;
        lastGoodPlan.current = res;
        setPlanResponse(res);
        setStatusBanner({
          message: `Completed ${res.session_id} (${res.status}) · Policy: ${cfg.controllerMode} · Verifier: ${
            res.verification?.overall_verdict ?? "N/A"
          } · Unmet TEU: ${res.plan?.unmet_demand_teu.toFixed(1) ?? "N/A"}`,
          kind: res.verification?.passed ? "ok" : "err",
        });
      } catch (err) {
        if (!isLatest()) return;
        // Restore the last good plan instead of leaving the PERCEIVED placeholder on screen.
        if (lastGoodPlan.current) {
          setPlanResponse(lastGoodPlan.current);
          setSelectedEventId(lastGoodPlan.current.event_id);
        }
        setStatusBanner({
          message: `Plan error: ${err instanceof Error ? err.message : String(err)}`,
          kind: "err",
        });
      } finally {
        if (isLatest()) setBusy(false);
      }
    },
    [controls]
  );

  useEffect(() => {
    let active = true;
    const bootstrap = async () => {
      try {
        const [h, l, reg, net, evs, fs] = await Promise.all([
          asciApi.getHealth(),
          asciApi.getLlmStatus(),
          asciApi.getRegistry(),
          asciApi.getNetwork(),
          asciApi.listEvents(),
          asciApi.getFeedsStatus(),
        ]);
        if (!active) return;
        setHealth(h);
        setLlmStatus(l);
        // The API names node capacity `capacity_teu_per_day`; keep the legacy field in sync for older views.
        setEntities(
          reg.map((e) => ({ ...e, daily_capacity_teu: e.capacity_teu_per_day ?? e.daily_capacity_teu ?? null }))
        );
        setBaseEdges(net.edges);
        setEvents(evs);
        setFeedsStatus(fs);
        setStatusBanner({
          message: `Ready. ${h.corridor}: ${net.node_count} nodes, ${net.edge_count} links. Sync feeds to pull live disruption reports.`,
          kind: "info",
        });
        // Measured data and provenance load in the background so the desk is usable immediately.
        void asciApi.getPortActivity().then((pa) => active && setPortActivity(pa)).catch(() => undefined);
        void asciApi.getDataSources().then((ds) => active && setDataSources(ds)).catch(() => undefined);

        if (evs.length > 0 && !selectedEventId) {
          const topEv = pickTopActiveEvent(evs);
          if (topEv) {
            void runPlanForEvent(topEv.event_id);
          }
        }
      } catch (err) {
        if (!active) return;
        const msg = err instanceof Error ? err.message : String(err);
        setStatusBanner({
          message: `Backend notice: ${msg}. (Start backend server on port 8000 via 'python -m uvicorn backend.app.main:app' to stream live corridor data)`,
          kind: "err",
        });
      }
    };
    void bootstrap();
    return () => {
      active = false;
    };
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const handlePollLive = useCallback(async () => {
    setBusy(true);
    setStatusBanner({
      message:
        "Polling LIVE GDACS, GDELT/India News RSS, Open-Meteo Weather & PortWatch...",
      kind: "info",
    });
    try {
      const rep = await asciApi.pollLiveFeeds();
      const [evs, fs, pa] = await Promise.all([
        refreshEvents(),
        asciApi.getFeedsStatus(),
        asciApi.getPortActivity().catch(() => null),
      ]);
      setFeedsStatus(fs);
      if (pa) setPortActivity(pa);
      const topEv = pickTopActiveEvent(evs);
      if (topEv) {
        await runPlanForEvent(topEv.event_id);
      }
      const statuses = rep.source_statuses ?? [];
      const offline = statuses
        .filter((s) => s.fetch_mode === "unavailable")
        .map((s) => s.source);
      setStatusBanner({
        message:
          `Live sync: ${rep.signals_collected} reports -> ${rep.events_persisted} network events (${evs.length} total).` +
          (topEv ? ` Planned ${topEv.primary_entity_id}.` : " No report touched a network node.") +
          (offline.length ? ` Unreachable: ${offline.join(", ")}.` : ""),
        kind: statuses.length > 0 && offline.length === statuses.length ? "err" : "ok",
      });
    } catch (err) {
      setStatusBanner({
        message: `Live feed poll error: ${
          err instanceof Error ? err.message : String(err)
        }`,
        kind: "err",
      });
    } finally {
      setBusy(false);
    }
  }, [pickTopActiveEvent, refreshEvents, runPlanForEvent]);

  const handleIngestAndPlan = async (overridePreset?: PlannerControlsState) => {
    const cfg = overridePreset ?? controls;
    setBusy(true);
    setStatusBanner({
      message: "Running Stage A entity resolution & disruption perception...",
      kind: "info",
    });
    try {
      if (!cfg.headline.trim() && !cfg.rawText.trim()) {
        setStatusBanner({
          message: "Paste a real disruption report (headline or text) before ingesting.",
          kind: "err",
        });
        setBusy(false);
        return;
      }
      const ev = await asciApi.ingestEvent({
        raw_headline: cfg.headline,
        raw_text: cfg.rawText,
        trust_tier: cfg.trustTier,
        primary_entity_id: cfg.primaryEntityId ?? undefined,
        affected_entity_ids: cfg.affectedEntityIds,
        event_type: cfg.eventType ?? undefined,
        severity: cfg.severity ?? undefined,
        estimated_duration_days: cfg.estimatedDurationDays ?? undefined,
        enable_llm: cfg.enableLlm,
        llm_provider: cfg.llmProvider,
      });
      await refreshEvents();
      setActiveTab("overview");
      await runPlanForEvent(ev.event_id, cfg);
    } catch (err) {
      setStatusBanner({
        message: `Ingestion error: ${
          err instanceof Error ? err.message : String(err)
        }`,
        kind: "err",
      });
      setBusy(false);
    }
  };

  const handleRecordDecision = async (
    decision: "APPROVE" | "EDIT" | "REJECT",
    modifications?: Record<string, unknown>
  ) => {
    if (!planResponse?.plan) return;
    setBusy(true);
    try {
      const res = await asciApi.recordDecision({
        plan_id: planResponse.plan.plan_id,
        session_id: planResponse.session_id,
        decision,
        planner_id: "control_tower_operator",
        comments: plannerComments.trim() || `Recorded ${decision} from React UI`,
        modifications: modifications ?? {},
      });
      if (decision === "APPROVE") {
        await refreshEvents();
      }
      setStatusBanner({
        message:
          `Decision #${res.decision_id} (${res.decision}) saved for ${res.plan_id}` +
          (res.event_status === "MITIGATED" ? " · Disruption marked MITIGATED" : "") +
          (res.indexed_citation_id
            ? ` · Indexed Loop L4 Playbook [${res.indexed_citation_id}]`
            : "."),
        kind: "ok",
      });
    } catch (err) {
      setStatusBanner({
        message: `Decision error: ${
          err instanceof Error ? err.message : String(err)
        }`,
        kind: "err",
      });
    } finally {
      setBusy(false);
    }
  };

  const handleMitigateEvent = useCallback(
    async (eventId: string, planId?: string | null, sessionId?: string | null) => {
      const targetEv = events.find((e) => e.event_id === eventId);
      const targetLabel = targetEv?.primary_entity_id ?? eventId;
      setBusy(true);
      setMitigatingEventId(eventId);
      setStatusBanner({
        message: `Recalculating bypass & rail diversion routes for ${targetLabel}...`,
        kind: "info",
      });
      try {
        const calcStart = Date.now();
        let effectivePlanId = planId ?? null;
        let effectiveSessionId = sessionId ?? null;

        // Calculate dedicated recovery routes for this port if not currently planned
        if (!effectivePlanId || planResponse?.event_id !== eventId) {
          const generated = await asciApi.generatePlan(eventId, {
            lambda_cost_budget: controls.lambdaBudget,
            k_hop_neighborhood: controls.kHop,
            risk_mode: controls.riskMode,
            propagation_tier: controls.propagationTier,
            solver_type: controls.solverType,
            controller_mode: controls.controllerMode,
            enable_llm: false,
            llm_provider: controls.llmProvider,
          });
          setPlanResponse(generated);
          setSelectedEventId(eventId);
          effectivePlanId = generated.plan?.plan_id ?? null;
          effectiveSessionId = generated.session_id ?? null;
        }

        const phase1Remaining = 1300 - (Date.now() - calcStart);
        if (phase1Remaining > 0) {
          await pauseMs(phase1Remaining);
        }

        setStatusBanner({
          message: `Applying recalculated diversion routes and restoring capacity at ${targetLabel}...`,
          kind: "info",
        });

        const res = await asciApi.mitigateEvent(eventId, {
          plan_id: effectivePlanId ?? undefined,
          session_id: effectiveSessionId ?? undefined,
          planner_id: "control_tower_operator",
          comments: plannerComments.trim() || "Mitigation plan applied from Control Tower UI",
        });

        await pauseMs(700);
        const updatedEvents = await refreshEvents();
        const remainingActive = updatedEvents.filter(
          (e) => e.status === "NEW" || e.status === "UPDATED"
        );

        if (remainingActive.length > 0) {
          const nextEv = pickTopActiveEvent(remainingActive);
          if (nextEv) {
            setStatusBanner({
              message: `Fixed ${res.event.primary_entity_id} · Re-optimizing routes around ${remainingActive.length} remaining disrupted port${remainingActive.length === 1 ? "" : "s"} (${nextEv.primary_entity_id})...`,
              kind: "info",
            });
            const nextPlan = await asciApi.generatePlan(nextEv.event_id, {
              lambda_cost_budget: controls.lambdaBudget,
              k_hop_neighborhood: controls.kHop,
              risk_mode: controls.riskMode,
              propagation_tier: controls.propagationTier,
              solver_type: controls.solverType,
              controller_mode: controls.controllerMode,
              enable_llm: controls.enableLlm,
              llm_provider: controls.llmProvider,
            });
            setSelectedEventId(nextEv.event_id);
            setPlanResponse(nextPlan);
            setStatusBanner({
              message:
                `Fixed ${res.event.primary_entity_id} (${eventId})` +
                (res.plan_id ? ` via ${res.plan_id}` : "") +
                ` · ${remainingActive.length} port disruption${remainingActive.length === 1 ? "" : "s"} still active (${nextEv.primary_entity_id} requires individual fix).`,
              kind: "ok",
            });
            return;
          }
        }

        setStatusBanner({
          message:
            `Mitigated ${res.event.primary_entity_id} (${eventId})` +
            (res.plan_id ? ` via ${res.plan_id}` : "") +
            (res.indexed_citation_id ? ` · Playbook [${res.indexed_citation_id}]` : "") +
            " · All active corridor disruptions resolved.",
          kind: "ok",
        });
      } catch (err) {
        setStatusBanner({
          message: `Mitigation error: ${err instanceof Error ? err.message : String(err)}`,
          kind: "err",
        });
      } finally {
        setMitigatingEventId(null);
        setBusy(false);
      }
    },
    [
      controls,
      events,
      pickTopActiveEvent,
      planResponse?.event_id,
      plannerComments,
      refreshEvents,
    ]
  );

  const handleReopenEvent = useCallback(
    async (eventId: string) => {
      setBusy(true);
      try {
        const ev = await asciApi.reopenEvent(eventId);
        await refreshEvents();
        setStatusBanner({
          message: `Reopened disruption ${ev.event_id} (${ev.primary_entity_id}) for active planning.`,
          kind: "info",
        });
      } catch (err) {
        setStatusBanner({
          message: `Reopen error: ${err instanceof Error ? err.message : String(err)}`,
          kind: "err",
        });
      } finally {
        setBusy(false);
      }
    },
    [refreshEvents]
  );

  const handleRefreshTelemetry = useCallback(async () => {
    setBusy(true);
    try {
      const tele = await asciApi.refreshTelemetry();
      const [h, src] = await Promise.all([
        asciApi.getHealth(),
        asciApi.getDataSources().catch(() => null),
      ]);
      setHealth(h);
      if (src) setDataSources(src);
      setStatusBanner({
        message: `Live telemetry refreshed · ECB USD/INR = ₹${tele.live_usd_inr.toFixed(2)} (${tele.fx_date}) · factor ${tele.fx_scale_factor.toFixed(4)}x`,
        kind: "ok",
      });
    } catch (err) {
      setStatusBanner({
        message: `Telemetry refresh error: ${err instanceof Error ? err.message : String(err)}`,
        kind: "err",
      });
    } finally {
      setBusy(false);
    }
  }, []);

  const runSelectedOrTopOptimization = useCallback(() => {
    const target =
      events.find((e) => e.event_id === selectedEventId) ??
      pickTopActiveEvent(events);
    // With no event yet, pull live reports first; there is no canned scenario to fall back on.
    if (target) void runPlanForEvent(target.event_id);
    else void handlePollLive();
  }, [events, selectedEventId, pickTopActiveEvent, runPlanForEvent, handlePollLive]);

  const activeDisruptionCount = events.filter(
    (e) => e.status === "NEW" || e.status === "UPDATED"
  ).length;
  const activeEvent =
    events.find((e) => e.event_id === (planResponse?.event_id ?? selectedEventId)) ??
    pickTopActiveEvent(events) ??
    null;

  return (
    <MotionConfig reducedMotion="user">
    <div className="min-h-screen w-full text-ink-primary">
      <div className="flex min-h-screen min-w-0 flex-col">
        <TopNavbar
          activeTab={activeTab}
          onSelectTab={setActiveTab}
          health={health}
          llmStatus={llmStatus}
          feedsStatus={feedsStatus}
          nodeCount={entities.length}
          edgeCount={baseEdges.length}
          alertCount={activeDisruptionCount}
          onOpenSearch={() => setSearchOpen(true)}
          onOpenCopilot={() => setCopilotOpen(true)}
          onOpenNotifications={() => setNotificationsOpen(true)}
          onPollLive={() => void handlePollLive()}
          onRefreshTelemetry={() => void handleRefreshTelemetry()}
          onRunOptimization={runSelectedOrTopOptimization}
          busy={busy}
        />

        <main className="mx-auto w-full max-w-[1440px] flex-1 px-4 pb-20 pt-10 sm:px-6 lg:px-8">
          <AnimatePresence mode="wait" initial={false}>
          <motion.div
            key={activeTab}
            initial={motionPreset.page.initial}
            animate={motionPreset.page.animate}
            exit={motionPreset.page.exit}
            transition={motionPreset.page.transition}
          >
          <PageHeader tab={activeTab} />
          {activeTab === "routes" && (
            <RoutePlannerView
              entities={entities}
              feedsStatus={feedsStatus}
              onSyncFeeds={() => void handlePollLive()}
              busy={busy}
            />
          )}

          {activeTab === "overview" && (
            <OverviewPage
              entities={entities}
              baseEdges={baseEdges}
              events={events}
              activeEvent={activeEvent}
              planResponse={planResponse}
              portActivity={portActivity}
              statusBanner={statusBanner}
              onOpenTab={setActiveTab}
              onMitigateEvent={(eid, pid, sid) => void handleMitigateEvent(eid, pid, sid)}
              onSelectNode={setInspectedNodeId}
              busy={busy}
              mitigatingEventId={mitigatingEventId}
            />
          )}

          {activeTab === "network" && (
            <NetworkView
              entities={entities}
              baseEdges={baseEdges}
              events={events}
              activeEvent={activeEvent}
              planResponse={planResponse}
              onSelectNode={setInspectedNodeId}
              onSelectEntity={(ent) => {
                setInspectedNodeId(ent.id);
                setStatusBanner({
                  message: `Selected ${ent.name} (${ent.id} · ${ent.entity_type} · ${ent.region})`,
                  kind: "info",
                });
              }}
            />
          )}

          {activeTab === "forecasting" && (
            <ForecastingView
              entities={entities}
              planResponse={planResponse}
              portActivity={portActivity}
              feedsStatus={feedsStatus}
            />
          )}

          {activeTab === "risk" && (
            <RiskView
              events={events}
              feedsStatus={feedsStatus}
              selectedEventId={selectedEventId}
              planResponse={planResponse}
              statusBanner={statusBanner}
              onSelectEventAndPlan={(id) => void runPlanForEvent(id)}
              onMitigateEvent={(eid, pid, sid) => void handleMitigateEvent(eid, pid, sid)}
              onReopenEvent={(eid) => void handleReopenEvent(eid)}
              onOpenOptimizationTab={() => setActiveTab("optimization")}
              controls={controls}
              onChangeControls={updateControls}
              onIngestAndPlan={(override) => void handleIngestAndPlan(override)}
              onPollLive={() => void handlePollLive()}
              busy={busy}
              mitigatingEventId={mitigatingEventId}
            />
          )}

          {activeTab === "optimization" && (
            <OptimizationView
              entities={entities}
              activeEvent={
                events.find((e) => e.event_id === selectedEventId) ??
                pickTopActiveEvent(events)
              }
              planResponse={planResponse}
              controls={controls}
              onChangeControls={updateControls}
              onRunOptimization={runSelectedOrTopOptimization}
              onMitigateEvent={(eid, pid, sid) => void handleMitigateEvent(eid, pid, sid)}
              onRecordDecision={handleRecordDecision}
              plannerComments={plannerComments}
              onChangePlannerComments={setPlannerComments}
              busy={busy}
              mitigatingEventId={mitigatingEventId}
            />
          )}

          {activeTab === "analytics" && (
            <AnalyticsView
              entities={entities}
              planResponse={planResponse}
              dataSources={dataSources}
            />
          )}
          </motion.div>
          </AnimatePresence>
        </main>

        <footer className="border-t border-paper-line bg-white">
          <div className="mx-auto flex w-full max-w-[1440px] flex-wrap items-center justify-between gap-3 px-4 py-6 text-[12px] text-ink-muted sm:px-6 lg:px-8">
            <span>
              ASCI v{health?.version ?? "3.0"} · {health?.corridor ?? "India automotive logistics network"}
            </span>
            <span className="font-mono text-[11px]">OR-Tools + HiGHS · L1–L3 verifier · cited briefings</span>
          </div>
        </footer>
      </div>

      {/* Global Search Modal (Ctrl+K) */}
      <GlobalSearchModal
        isOpen={searchOpen}
        onClose={() => setSearchOpen(false)}
        entities={entities}
        events={events}
        onSelectTab={setActiveTab}
        onSelectEvent={(id) => void runPlanForEvent(id)}
      />

      {/* 4. Live Notifications & Telemetry Drawer */}
      <NotificationDrawer
        isOpen={notificationsOpen}
        onClose={() => setNotificationsOpen(false)}
        events={events}
        feedsStatus={feedsStatus}
        onSelectEvent={(id) => void runPlanForEvent(id)}
      />

      {/* 5. Interactive Node Operations & Disruptions Sidebar */}
      <NodeDetailDrawer
        nodeId={inspectedNodeId}
        onClose={() => setInspectedNodeId(null)}
        entities={entities}
        baseEdges={baseEdges}
        events={events}
        planResponse={planResponse}
        feedsStatus={feedsStatus}
        onRunPlanForEvent={(id) => void runPlanForEvent(id)}
        onMitigateEvent={(eid, pid, sid) => void handleMitigateEvent(eid, pid, sid)}
        onReopenEvent={(eid) => void handleReopenEvent(eid)}
        onOpenWhatIf={() => setActiveTab("optimization")}
        busy={busy}
        mitigatingEventId={mitigatingEventId}
      />

      {/* 6. NLI-Verified Ask ASCI Corridor Copilot Drawer */}
      <CopilotDrawer
        open={copilotOpen}
        onClose={() => setCopilotOpen(false)}
        activePlanId={planResponse?.plan?.plan_id ?? null}
        llmProvider={controls.llmProvider}
      />
    </div>
    </MotionConfig>
  );
}

function tabFromLocation(): ActiveWorkspaceTab {
  const requested = new URLSearchParams(window.location.search).get("tab");
  // The simple route finder is the landing page; every other workspace is one tab away.
  return requested && Object.prototype.hasOwnProperty.call(PAGE_META, requested)
    ? (requested as ActiveWorkspaceTab)
    : "routes";
}

export default App;
