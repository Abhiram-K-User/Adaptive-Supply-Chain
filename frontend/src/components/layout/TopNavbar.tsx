import { useEffect, useState } from "react";
import { AnimatePresence, LayoutGroup, motion } from "framer-motion";
import { Bell, Menu, Play, RefreshCw, Search, Sparkles, X } from "lucide-react";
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
  onOpenCopilot?: () => void;
  onOpenNotifications: () => void;
  onPollLive: () => void;
  onRefreshTelemetry?: () => void;
  onRunOptimization: () => void;
  busy: boolean;
}

interface NavItem {
  id: ActiveWorkspaceTab;
  label: string;
}

/** Sections mirror the workflow: see the network, understand the risk, decide. */
export const NAV_GROUPS: { label: string; items: NavItem[] }[] = [
  {
    label: "Operations",
    items: [
      { id: "routes", label: "Routes" },
      { id: "overview", label: "Overview" },
      { id: "network", label: "Network" },
    ],
  },
  {
    label: "Intelligence",
    items: [
      { id: "forecasting", label: "Forecast" },
      { id: "risk", label: "Risk" },
    ],
  },
  {
    label: "Decision",
    items: [
      { id: "optimization", label: "Optimise" },
      { id: "analytics", label: "Records" },
    ],
  },
];

const isMac = typeof navigator !== "undefined" && /Mac|iPhone|iPad/.test(navigator.platform);

function useScrolled(threshold = 4) {
  const [scrolled, setScrolled] = useState(false);
  useEffect(() => {
    const onScroll = () => setScrolled(window.scrollY > threshold);
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, [threshold]);
  return scrolled;
}

function AlertBadge({ count }: { count: number }) {
  if (count <= 0) return null;
  return (
    <span className="ml-1.5 inline-flex h-[18px] min-w-[18px] items-center justify-center rounded-full bg-brick px-1 font-mono text-[10px] font-semibold leading-none text-white">
      {count > 99 ? "99+" : count}
    </span>
  );
}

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
  onOpenCopilot,
  onOpenNotifications,
  onPollLive,
  onRefreshTelemetry,
  onRunOptimization,
  busy,
}: TopNavbarProps) {
  const scrolled = useScrolled();
  const [mobileOpen, setMobileOpen] = useState(false);

  const provider = llmStatus?.configured ? llmStatus.active_provider : "deterministic";
  const lastSync = feedsStatus?.last_polled_at
    ? new Date(feedsStatus.last_polled_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })
    : null;
  const healthStatus = health?.status?.toLowerCase();
  const online = healthStatus === "ok" || healthStatus === "healthy";
  const fxRate = feedsStatus?.live_telemetry?.live_usd_inr;

  const select = (tab: ActiveWorkspaceTab) => {
    setMobileOpen(false);
    onSelectTab(tab);
  };

  // Close the mobile menu when the viewport grows past the breakpoint.
  useEffect(() => {
    const mq = window.matchMedia("(min-width: 1024px)");
    const onChange = () => mq.matches && setMobileOpen(false);
    mq.addEventListener("change", onChange);
    return () => mq.removeEventListener("change", onChange);
  }, []);

  return (
    <>
      <header
        className={`sticky top-0 z-40 border-b bg-white/90 backdrop-blur-md transition-[border-color,box-shadow] duration-200 ${
          scrolled ? "border-paper-line shadow-[0_1px_12px_-6px_rgba(15,23,42,0.12)]" : "border-transparent"
        }`}
      >
        <div className="mx-auto flex h-16 max-w-[1440px] items-center gap-6 px-4 sm:px-6 lg:px-8">
          <button
            type="button"
            onClick={() => select("overview")}
            className="shrink-0 rounded-md"
            aria-label="asci corridor desk: go to overview"
          >
            <BrandLogo />
          </button>

          {/* Desktop navigation */}
          <nav aria-label="Primary" className="hidden min-w-0 flex-1 items-center lg:flex">
            <LayoutGroup id="primary-nav">
              <ul className="flex items-center">
                {NAV_GROUPS.map((group, gi) => (
                  <li key={group.label} className="flex items-center">
                    {gi > 0 && <span className="mx-2 h-4 w-px bg-paper-line" aria-hidden="true" />}
                    <ul className="flex items-center gap-0.5" aria-label={group.label}>
                      {group.items.map((item) => {
                        const active = activeTab === item.id;
                        return (
                          <li key={item.id}>
                            <button
                              type="button"
                              onClick={() => select(item.id)}
                              aria-current={active ? "page" : undefined}
                              className={`relative flex items-center rounded-full px-3 py-1.5 text-[14px] transition-colors duration-150 ${
                                active ? "font-semibold text-ink-primary" : "font-medium text-ink-secondary hover:text-ink-primary"
                              }`}
                            >
                              {active && (
                                <motion.span
                                  layoutId="nav-active"
                                  className="absolute inset-0 rounded-full bg-paper-sunk"
                                  transition={{ type: "spring", stiffness: 500, damping: 40 }}
                                />
                              )}
                              <span className="relative">{item.label}</span>
                              {item.id === "risk" && (
                                <span className="relative">
                                  <AlertBadge count={alertCount} />
                                </span>
                              )}
                            </button>
                          </li>
                        );
                      })}
                    </ul>
                  </li>
                ))}
              </ul>
            </LayoutGroup>
          </nav>

          <div className="ml-auto flex shrink-0 items-center gap-1.5">
            <button
              type="button"
              onClick={onOpenSearch}
              className="hidden h-9 items-center gap-2 rounded-full border border-paper-line bg-white pl-3 pr-1.5 text-[13px] text-ink-muted transition-colors hover:border-gray-300 hover:text-ink-primary xl:inline-flex"
            >
              <Search className="h-3.5 w-3.5" />
              <span className="pr-6">Search ports, plants, events</span>
              <span className="kbd">{isMac ? "⌘K" : "Ctrl K"}</span>
            </button>
            <button
              type="button"
              onClick={onOpenSearch}
              className="flex h-9 w-9 items-center justify-center rounded-full text-ink-secondary transition-colors hover:bg-paper-hover hover:text-ink-primary xl:hidden"
              aria-label="Search"
            >
              <Search className="h-4 w-4" />
            </button>
            {onOpenCopilot && (
              <button
                type="button"
                onClick={onOpenCopilot}
                className="inline-flex h-9 items-center gap-1.5 rounded-full border border-emerald-200 bg-emerald-50/70 px-3 text-[12px] font-semibold text-emerald-800 transition-colors hover:border-emerald-300 hover:bg-emerald-100"
                title="Open DeBERTa-v3 NLI-Verified Corridor Copilot"
              >
                <Sparkles className="h-3.5 w-3.5" />
                <span className="hidden md:inline">Ask ASCI</span>
              </button>
            )}
            <button
              type="button"
              onClick={onOpenNotifications}
              className="relative flex h-9 w-9 items-center justify-center rounded-full text-ink-secondary transition-colors hover:bg-paper-hover hover:text-ink-primary"
              aria-label={alertCount > 0 ? `Disruption alerts (${alertCount} active)` : "Disruption alerts"}
            >
              <Bell className="h-4 w-4" />
              {alertCount > 0 && (
                <span className="absolute right-1.5 top-1.5 h-2 w-2 rounded-full bg-brick ring-2 ring-white" />
              )}
            </button>
            <button
              type="button"
              onClick={onRunOptimization}
              disabled={busy}
              className="btn-lime ml-1 h-9 px-4"
            >
              {busy ? (
                <RefreshCw className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <Play className="h-3.5 w-3.5 fill-current" />
              )}
              <span className="hidden sm:inline">{busy ? "Working…" : "Run optimisation"}</span>
            </button>
            <button
              type="button"
              onClick={() => setMobileOpen((v) => !v)}
              className="ml-1 flex h-9 w-9 items-center justify-center rounded-full text-ink-primary transition-colors hover:bg-paper-hover lg:hidden"
              aria-label={mobileOpen ? "Close menu" : "Open menu"}
              aria-expanded={mobileOpen}
              aria-controls="mobile-nav"
            >
              {mobileOpen ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}
            </button>
          </div>
        </div>

        {/* Mobile navigation */}
        <AnimatePresence initial={false}>
          {mobileOpen && (
            <motion.nav
              id="mobile-nav"
              aria-label="Primary"
              key="mobile-nav"
              initial={{ height: 0, opacity: 0 }}
              animate={{ height: "auto", opacity: 1 }}
              exit={{ height: 0, opacity: 0 }}
              transition={{ duration: 0.2, ease: [0.22, 1, 0.36, 1] }}
              className="overflow-hidden border-t border-paper-line bg-white lg:hidden"
            >
              <div className="mx-auto grid max-w-[1440px] gap-5 px-4 py-4 sm:grid-cols-3 sm:px-6">
                {NAV_GROUPS.map((group) => (
                  <div key={group.label}>
                    <div className="eyebrow mb-2">{group.label}</div>
                    <ul className="space-y-0.5">
                      {group.items.map((item) => {
                        const active = activeTab === item.id;
                        return (
                          <li key={item.id}>
                            <button
                              type="button"
                              onClick={() => select(item.id)}
                              aria-current={active ? "page" : undefined}
                              className={`flex w-full items-center rounded-lg px-3 py-2 text-left text-[15px] transition-colors ${
                                active
                                  ? "bg-paper-sunk font-semibold text-ink-primary"
                                  : "text-ink-secondary hover:bg-paper-hover hover:text-ink-primary"
                              }`}
                            >
                              {item.label}
                              {item.id === "risk" && <AlertBadge count={alertCount} />}
                            </button>
                          </li>
                        );
                      })}
                    </ul>
                  </div>
                ))}
              </div>
            </motion.nav>
          )}
        </AnimatePresence>
      </header>

      {/* System status: what the desk is connected to right now */}
      <div className="border-b border-paper-line bg-white">
        <div className="mx-auto flex max-w-[1440px] flex-wrap items-center justify-between gap-x-6 gap-y-2 px-4 py-2 sm:px-6 lg:px-8">
          <dl className="flex flex-wrap items-center gap-x-5 gap-y-1 font-mono text-[11px] text-ink-muted">
            <div className="inline-flex items-center gap-1.5">
              <span
                className={`h-1.5 w-1.5 rounded-full ${online ? "bg-moss" : "bg-ochre"}`}
                aria-hidden="true"
              />
              <dt className="sr-only">Backend</dt>
              <dd className={online ? "text-ink-secondary" : "text-ochre"}>
                {online ? "Backend online" : "Backend not reached"}
              </dd>
            </div>
            <div>
              <dt className="sr-only">Network</dt>
              <dd>
                {nodeCount > 0
                  ? `${nodeCount.toLocaleString()} nodes · ${edgeCount.toLocaleString()} links`
                  : "Registry not loaded"}
              </dd>
            </div>
            {fxRate ? (
              <div>
                <dt className="sr-only">Exchange rate</dt>
                <dd>USD/INR ₹{fxRate.toFixed(2)}</dd>
              </div>
            ) : null}
            <div>
              <dt className="sr-only">Language model</dt>
              <dd>LLM {provider}</dd>
            </div>
            <div>
              <dt className="sr-only">Last feed sync</dt>
              <dd>{lastSync ? `Synced ${lastSync}` : "Not synced yet"}</dd>
            </div>
          </dl>

          <div className="flex items-center gap-1">
            {onRefreshTelemetry && (
              <button
                type="button"
                onClick={onRefreshTelemetry}
                disabled={busy}
                className="inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-[12px] font-medium text-ink-secondary transition-colors hover:bg-paper-hover hover:text-ink-primary disabled:opacity-50"
                title="Refresh live ECB USD/INR exchange rate"
              >
                <RefreshCw className="h-3 w-3" />
                Refresh FX
              </button>
            )}
            <button
              type="button"
              onClick={onPollLive}
              disabled={busy}
              className="inline-flex items-center gap-1.5 rounded-full border border-paper-line px-2.5 py-1 text-[12px] font-medium text-ink-primary transition-colors hover:border-gray-300 hover:bg-paper-hover disabled:opacity-50"
              title="Pull live GDACS alerts, Indian news, Open-Meteo weather and IMF PortWatch now"
            >
              <RefreshCw className={`h-3 w-3 ${busy ? "animate-spin" : ""}`} />
              Sync feeds
            </button>
          </div>
        </div>
      </div>
    </>
  );
}

export default TopNavbar;
