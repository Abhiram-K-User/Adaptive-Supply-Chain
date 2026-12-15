import { Bell, FileText, Play, RefreshCw, Search } from "lucide-react";
import { BrandLogo } from "../common/BrandLogo";
import type {
  ActiveWorkspaceTab,
  FeedsStatusResponse,
  HealthResponse,
  LLMStatusResponse,
} from "../../types/asci";

interface TopNavbarProps {
  activeTab: ActiveWorkspaceTab;
  onSelectTab: (tab: ActiveWorkspaceTab) => void;
  health?: HealthResponse | null;
  llmStatus: LLMStatusResponse | null;
  feedsStatus: FeedsStatusResponse | null;
  nodeCount?: number;
  edgeCount?: number;
  alertCount: number;
  onOpenSearch: () => void;
  onOpenNotifications: () => void;
  onPollLive: () => void;
  onRunOptimization: () => void;
  autoPollEnabled: boolean;
  onToggleAutoPoll: () => void;
  busy: boolean;
}

const TABS: { id: ActiveWorkspaceTab; label: string }[] = [
  { id: "routes", label: "Routes" },
  { id: "overview", label: "Overview" },
  { id: "network", label: "Network" },
  { id: "inventory", label: "Inventory" },
  { id: "forecasting", label: "Forecast" },
  { id: "suppliers", label: "Suppliers" },
  { id: "risk", label: "Risk" },
  { id: "optimization", label: "Optimise" },
  { id: "analytics", label: "Records" },
];

export function TopNavbar({
  activeTab,
  onSelectTab,
  health,
  llmStatus,
  feedsStatus,
  nodeCount = 0,
  edgeCount = 0,
  alertCount,
  onOpenSearch,
  onOpenNotifications,
  onPollLive,
  onRunOptimization,
  autoPollEnabled,
  onToggleAutoPoll,
  busy,
}: TopNavbarProps) {
  const provider = llmStatus?.configured ? llmStatus.active_provider : "deterministic";
  const lastSync = feedsStatus?.last_polled_at
    ? new Date(feedsStatus.last_polled_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })
    : null;
  const online = health?.status ? health.status.toLowerCase() === "ok" || health.status.toLowerCase() === "healthy" : false;

  return (
    <div className="sticky top-0 z-30 px-4 pt-3 sm:px-6">
      <div className="mx-auto max-w-[1480px]">
        {/* Floating bar: brand, sections, primary actions */}
        <nav className="flex items-center gap-3 rounded-2xl border border-paper-line bg-paper-card/90 px-3 py-2 shadow-card backdrop-blur-md">
          <button type="button" onClick={() => onSelectTab("overview")} className="shrink-0 rounded-lg pr-2">
            <BrandLogo />
          </button>

          <div className="hidden min-w-0 flex-1 items-center gap-0.5 overflow-x-auto lg:flex">
            {TABS.map((tab) => {
              const active = activeTab === tab.id;
              return (
                <button
                  key={tab.id}
                  type="button"
                  onClick={() => onSelectTab(tab.id)}
                  className={`relative whitespace-nowrap rounded-full px-3 py-1.5 text-[13px] transition ${
                    active
                      ? "bg-paper-sunk font-semibold text-ink-primary ring-1 ring-paper-line"
                      : "text-ink-secondary hover:bg-paper-hover hover:text-ink-primary"
                  }`}
                >
                  {tab.label}
                  {tab.id === "risk" && alertCount > 0 && (
                    <span className="ml-1.5 inline-flex h-4 min-w-4 items-center justify-center rounded-full bg-brick px-1 font-mono text-[9.5px] font-semibold text-white">
                      {alertCount}
                    </span>
                  )}
                </button>
              );
            })}
          </div>

          <select
            value={activeTab}
            onChange={(e) => onSelectTab(e.target.value as ActiveWorkspaceTab)}
            className="min-w-0 flex-1 rounded-full border px-3 py-1.5 text-[13px] lg:hidden"
            aria-label="Section"
          >
            {TABS.map((tab) => (
              <option key={tab.id} value={tab.id}>
                {tab.label}
              </option>
            ))}
          </select>

          <div className="ml-auto flex shrink-0 items-center gap-1.5">
            <button
              type="button"
              onClick={onOpenSearch}
              className="hidden items-center gap-2 rounded-full border border-paper-line bg-paper-sunk px-3 py-1.5 text-[12.5px] text-ink-muted transition hover:text-ink-primary xl:inline-flex"
            >
              <Search className="h-3.5 w-3.5" />
              Search
              <span className="kbd">Ctrl K</span>
            </button>
            <button
              type="button"
              onClick={onOpenSearch}
              className="flex h-8 w-8 items-center justify-center rounded-full text-ink-secondary hover:bg-paper-hover xl:hidden"
              title="Search (Ctrl K)"
            >
              <Search className="h-4 w-4" />
            </button>
            <button
              type="button"
              onClick={onOpenNotifications}
              className="relative flex h-8 w-8 items-center justify-center rounded-full text-ink-secondary transition hover:bg-paper-hover hover:text-ink-primary"
              title="Disruption alerts"
            >
              <Bell className="h-4 w-4" />
              {alertCount > 0 && (
                <span className="absolute right-1 top-1 h-2 w-2 rounded-full bg-brick ring-2 ring-paper-card" />
              )}
            </button>
            <button type="button" onClick={onRunOptimization} disabled={busy} className="btn-lime">
              <Play className="h-3.5 w-3.5 fill-current" />
              <span className="hidden sm:inline">Run optimisation</span>
              <span className="sm:hidden">Run</span>
            </button>
          </div>
        </nav>

        {/* Desk status: what the system is connected to right now */}
        <div className="mt-2 flex flex-wrap items-center justify-between gap-2 px-1">
          <div className="flex flex-wrap items-center gap-x-4 gap-y-1 font-mono text-[11px] text-ink-muted">
            <span className="inline-flex items-center gap-1.5">
              <span className={`h-1.5 w-1.5 rounded-full ${online ? "bg-moss" : "bg-ochre"}`} />
              {online ? "backend online" : "backend not reached"}
            </span>
            <span>
              {nodeCount > 0
                ? `${nodeCount.toLocaleString()} nodes · ${edgeCount.toLocaleString()} links`
                : "registry not loaded"}
            </span>
            {health?.network_scale && <span>{health.network_scale}</span>}
            <span>llm: {provider}</span>
            <span>{lastSync ? `last sync ${lastSync}` : "not synced yet"}</span>
          </div>

          <div className="flex items-center gap-1.5">
            <button
              type="button"
              onClick={onToggleAutoPoll}
              className="inline-flex items-center gap-2 rounded-full px-2.5 py-1 text-[12px] text-ink-secondary transition hover:bg-paper-hover"
              title="Poll live feeds in the background"
            >
              <span
                className={`relative inline-block h-4 w-7 rounded-full transition ${
                  autoPollEnabled ? "bg-olive-600" : "bg-paper-line"
                }`}
              >
                <span
                  className={`absolute top-0.5 h-3 w-3 rounded-full bg-white shadow-sm transition-all ${
                    autoPollEnabled ? "left-3.5" : "left-0.5"
                  }`}
                />
              </span>
              Auto-poll
            </button>
            <button
              type="button"
              onClick={onPollLive}
              disabled={busy}
              className="inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-[12px] text-ink-secondary transition hover:bg-paper-hover disabled:opacity-50"
              title="Pull live GDACS alerts, Indian news, Open-Meteo weather and IMF PortWatch now"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${busy ? "animate-spin" : ""}`} />
              Sync feeds
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}

export default TopNavbar;
