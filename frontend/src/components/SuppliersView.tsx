import { useMemo, useState } from "react";
import { Anchor, Search, Ship } from "lucide-react";
import { HorizontalBarChart } from "./charts/Charts";
import { KpiCard } from "./common/KpiCard";
import type {
  CanonicalEntity,
  DisruptionEvent,
  FeedsStatusResponse,
  PortActivityResponse,
} from "../types/asci";

interface SuppliersViewProps {
  entities: CanonicalEntity[];
  feedsStatus: FeedsStatusResponse | null;
  portActivity?: PortActivityResponse | null;
  events?: DisruptionEvent[];
}

type PortStatus = "NORMAL" | "BELOW BASELINE" | "ANOMALY" | "NO DATA";

function statusFor(z: number | null): PortStatus {
  if (z === null) return "NO DATA";
  if (z <= -2) return "ANOMALY";
  if (z <= -1) return "BELOW BASELINE";
  return "NORMAL";
}

/** Gateway ports with published throughput and measured IMF PortWatch activity. */
export function SuppliersView({ entities, portActivity = null, events = [] }: SuppliersViewProps) {
  const [searchTerm, setSearchTerm] = useState("");

  const rows = useMemo(() => {
    const activity = new Map((portActivity?.ports ?? []).map((p) => [p.id, p]));
    return entities
      .filter((e) => e.entity_type === "PORT")
      .map((p) => {
        const a = activity.get(p.id);
        const activeEvents = events.filter(
          (ev) => (ev.status === "NEW" || ev.status === "UPDATED") && ev.affected_entity_ids.includes(p.id)
        );
        return {
          id: p.id,
          name: p.name,
          region: p.region,
          capacity: p.capacity_teu_per_day ?? p.daily_capacity_teu ?? 0,
          annualTeu: (p.metadata?.annual_teu as number | undefined) ?? null,
          capacityBasis: (p.metadata?.capacity_basis as string | undefined) ?? "",
          baseline: a?.baseline_daily_calls ?? null,
          latest: a?.latest_calls ?? null,
          latestDate: a?.latest_date ?? null,
          z: a?.z_score ?? null,
          status: statusFor(a?.z_score ?? null),
          activeEvents: activeEvents.length,
        };
      })
      .sort((x, y) => y.capacity - x.capacity);
  }, [entities, portActivity, events]);

  const filtered = rows.filter((r) => {
    const q = searchTerm.trim().toLowerCase();
    return !q || r.name.toLowerCase().includes(q) || r.id.toLowerCase().includes(q) || r.region.toLowerCase().includes(q);
  });

  const measured = rows.filter((r) => r.latest !== null);
  const below = rows.filter((r) => r.status === "ANOMALY" || r.status === "BELOW BASELINE");
  const totalTeu = rows.reduce((s, r) => s + (r.annualTeu ?? 0), 0);
  const disrupted = rows.filter((r) => r.activeEvents > 0);

  const barItems = rows.map((r) => ({
    id: r.id,
    label: r.name,
    value: Math.round(r.latest ?? 0),
    // Scale so bar colour follows the PortWatch status, not the chart's utilisation thresholds.
    max: Math.max(1, Math.max(r.latest ?? 0, r.baseline ?? 0) * 1.4),
    secondaryValue: r.baseline !== null ? `mean ${r.baseline.toFixed(1)}/d` : "no data",
    status: (r.status === "ANOMALY" ? "critical" : r.status === "BELOW BASELINE" ? "warning" : "healthy") as
      | "critical"
      | "warning"
      | "healthy",
  }));

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-3.5 sm:grid-cols-4">
        <KpiCard
          title="Container Gateways"
          value={rows.length}
          comparison={`${(totalTeu / 1e6).toFixed(1)}M TEU/yr published + derived`}
          status="info"
          trend="neutral"
          subtitle="FY2025-26 throughput"
        />
        <KpiCard
          title="Measured Today"
          value={portActivity ? measured.length : "—"}
          comparison={measured[0]?.latestDate ? `PortWatch day ${measured[0].latestDate}` : portActivity?.error ?? "Loading…"}
          status="info"
          trend="neutral"
          subtitle="Ports with AIS vessel-call data"
        />
        <KpiCard
          title="Below Baseline"
          value={portActivity ? below.length : "—"}
          comparison="z ≤ -1 vs prior days"
          status={below.length ? "warning" : "healthy"}
          trend="neutral"
          subtitle="Latest day vs PortWatch history"
        />
        <KpiCard
          title="Ports With Active Events"
          value={disrupted.length}
          comparison={disrupted.map((d) => d.id.replace("PORT_", "")).slice(0, 3).join(", ") || "none"}
          status={disrupted.length ? "critical" : "healthy"}
          trend="neutral"
          subtitle="From ingested live reports"
        />
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        <div className="rounded-md border border-light-border bg-white p-4 shadow-sm dark:border-dark-border dark:bg-dark-card">
          <h3 className="flex items-center gap-2 border-b border-light-border pb-2.5 text-xs font-bold uppercase tracking-wider dark:border-dark-border">
            <Ship className="h-4 w-4" /> Latest daily vessel calls
          </h3>
          <div className="mt-3">
            {measured.length ? (
              <HorizontalBarChart items={barItems} valueUnit="calls" />
            ) : (
              <div className="p-6 text-center text-[12.5px] text-ink-muted">
                {portActivity?.error ? `IMF PortWatch unavailable: ${portActivity.error}` : "Loading IMF PortWatch…"}
              </div>
            )}
          </div>
          <div className="mt-2 text-[10.5px] text-ink-muted">Source: IMF PortWatch (AIS), published with a few days&apos; lag.</div>
        </div>

        <div className="overflow-hidden rounded-md border border-light-border bg-white shadow-sm lg:col-span-2 dark:border-dark-border dark:bg-dark-card">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-light-border bg-light-elevated p-3.5 dark:border-dark-border dark:bg-dark-surface">
            <h3 className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider">
              <Anchor className="h-4 w-4" /> Gateway ports
            </h3>
            <div className="relative">
              <Search className="pointer-events-none absolute left-2.5 top-2 h-3.5 w-3.5 text-ink-muted" />
              <input
                type="text"
                value={searchTerm}
                onChange={(e) => setSearchTerm(e.target.value)}
                placeholder="Search port or state"
                className="h-8 rounded-xl border border-light-border bg-white pl-8 pr-2.5 text-xs focus:outline-none dark:border-dark-border dark:bg-dark-surface"
              />
            </div>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full border-collapse text-left text-xs">
              <thead>
                <tr className="border-b border-light-border text-[10px] font-bold uppercase tracking-wider text-light-text-muted dark:border-dark-border">
                  <th className="px-3 py-2.5">Port</th>
                  <th className="px-3 py-2.5 text-right">TEU/day</th>
                  <th className="px-3 py-2.5 text-right">Calls (latest)</th>
                  <th className="px-3 py-2.5 text-right">90-day mean</th>
                  <th className="px-3 py-2.5 text-right">z</th>
                  <th className="px-3 py-2.5 text-center">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-light-border dark:divide-dark-border">
                {filtered.map((r) => (
                  <tr key={r.id} title={r.capacityBasis}>
                    <td className="px-3 py-2">
                      <div className="font-semibold">{r.name}</div>
                      <div className="text-[10px] text-ink-muted">
                        {r.region} · {r.capacityBasis.startsWith("DERIVED") ? "TEU derived" : "TEU published"}
                        {r.activeEvents ? ` · ${r.activeEvents} active event${r.activeEvents > 1 ? "s" : ""}` : ""}
                      </div>
                    </td>
                    <td className="px-3 py-2 text-right font-mono">{Math.round(r.capacity).toLocaleString()}</td>
                    <td className="px-3 py-2 text-right font-mono">{r.latest ?? "—"}</td>
                    <td className="px-3 py-2 text-right font-mono">{r.baseline?.toFixed(1) ?? "—"}</td>
                    <td className="px-3 py-2 text-right font-mono">{r.z?.toFixed(2) ?? "—"}</td>
                    <td className="px-3 py-2 text-center">
                      <span
                        className={`rounded-full px-2 py-0.5 font-mono text-[10px] font-bold ${
                          r.status === "ANOMALY"
                            ? "bg-rose-100 text-rose-800"
                            : r.status === "BELOW BASELINE"
                            ? "bg-amber-100 text-amber-800"
                            : r.status === "NO DATA"
                            ? "bg-slate-100 text-slate-600"
                            : "bg-emerald-100 text-emerald-800"
                        }`}
                      >
                        {r.status}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </div>
  );
}

export default SuppliersView;
