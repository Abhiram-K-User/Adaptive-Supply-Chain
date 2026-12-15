import { useMemo, useState } from "react";
import { Activity, CloudRain, Ship } from "lucide-react";
import { TrendAreaChart } from "./charts/Charts";
import { KpiCard } from "./common/KpiCard";
import type {
  CanonicalEntity,
  FeedsStatusResponse,
  PlanResponse,
  PortActivityResponse,
} from "../types/asci";

interface ForecastingViewProps {
  entities: CanonicalEntity[];
  planResponse: PlanResponse | null;
  portActivity?: PortActivityResponse | null;
  feedsStatus?: FeedsStatusResponse | null;
}

/**
 * Measured signals and model outputs only:
 *  - IMF PortWatch daily vessel calls per port (AIS), against each port's 90-day mean
 *  - Open-Meteo 2-day forecasts at every network node (pulled by "Sync feeds")
 *  - Time-to-line-stop rows from the last solved plan (Stage B/E model output)
 */
export function ForecastingView({
  entities,
  planResponse,
  portActivity = null,
  feedsStatus = null,
}: ForecastingViewProps) {
  const ports = portActivity?.ports ?? [];
  const [selectedPort, setSelectedPort] = useState<string>("ALL");
  const lineStopForecast = planResponse?.dashboard?.line_stop_forecast ?? [];
  const weather = feedsStatus?.weather_telemetry ?? [];

  const chartData = useMemo(() => {
    if (selectedPort === "ALL") {
      return (portActivity?.network_daily ?? []).map((d) => ({
        label: d.date.slice(5),
        seriesA: d.baseline,
        seriesB: d.calls,
      }));
    }
    const row = ports.find((p) => p.id === selectedPort);
    if (!row) return [];
    return row.series.map((pt) => ({
      label: pt.date.slice(5),
      seriesA: row.baseline_daily_calls ?? 0,
      seriesB: pt.calls,
    }));
  }, [selectedPort, ports, portActivity]);

  const belowBaseline = ports.filter((p) => p.z_score !== null && p.z_score <= -1);
  const weatherAlerts = weather.filter((w) => w.alert_color && w.alert_color !== "GREEN");
  const criticalPlants = lineStopForecast.filter((r) => r.critical);
  const entityName = (id: string) => entities.find((e) => e.id === id)?.name ?? id;

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-3.5 sm:grid-cols-4">
        <KpiCard
          title="Ports Below Baseline"
          value={ports.length ? belowBaseline.length : "—"}
          comparison={ports.length ? `of ${ports.length} ports (z ≤ -1)` : portActivity?.error ?? "Loading PortWatch…"}
          status={belowBaseline.length ? "warning" : "healthy"}
          trend="neutral"
          subtitle="Latest PortWatch day vs prior days"
        />
        <KpiCard
          title="Weather Alerts"
          value={weather.length ? weatherAlerts.length : "—"}
          comparison={weather.length ? `of ${weather.length} monitored nodes` : "Sync feeds to load"}
          status={weatherAlerts.length ? "warning" : "healthy"}
          trend="neutral"
          subtitle="Open-Meteo 2-day forecast thresholds"
        />
        <KpiCard
          title="Plants Near Line-Stop"
          value={planResponse ? criticalPlants.length : "—"}
          comparison={planResponse ? `of ${lineStopForecast.length} plants in plan` : "Solve a plan to forecast"}
          status={criticalPlants.length ? "critical" : "healthy"}
          trend="neutral"
          subtitle="Model output: cover minus expected delay"
        />
        <KpiCard
          title="Port Activity Data"
          value={ports.length ? ports.reduce((s, p) => s + p.series.length, 0) : "—"}
          unit="port-days"
          comparison={ports[0]?.latest_date ? `latest ${ports[0].latest_date}` : "—"}
          status="info"
          trend="neutral"
          subtitle="IMF PortWatch AIS observations"
        />
      </div>

      <div className="rounded-md border border-light-border bg-white p-4 shadow-sm dark:border-dark-border dark:bg-dark-card">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-light-border pb-3 dark:border-dark-border">
          <div>
            <h3 className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-light-text-primary dark:text-dark-text-primary">
              <Ship className="h-4 w-4" /> Port activity (measured)
            </h3>
            <p className="text-[11px] text-light-text-muted dark:text-dark-text-muted">
              Daily vessel calls from IMF PortWatch against the 90-day mean recorded when the network was built.
            </p>
          </div>
          <select
            value={selectedPort}
            onChange={(e) => setSelectedPort(e.target.value)}
            className="h-8 rounded-xl border border-light-border bg-white px-2.5 text-xs text-light-text-primary focus:outline-none dark:border-dark-border dark:bg-dark-surface dark:text-dark-text-primary"
          >
            <option value="ALL">All network ports</option>
            {ports.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
          </select>
        </div>
        <div className="mt-4">
          {chartData.length > 1 ? (
            <TrendAreaChart
              data={chartData}
              seriesAName="90-day mean"
              seriesBName="Observed calls"
              height={240}
              unit="calls"
            />
          ) : (
            <div className="flex h-[240px] items-center justify-center text-[12.5px] text-ink-muted">
              {portActivity?.error ? `IMF PortWatch unavailable: ${portActivity.error}` : "Loading IMF PortWatch…"}
            </div>
          )}
        </div>
        <div className="mt-2 text-right text-[10.5px] text-ink-muted">
          Source:{" "}
          <a className="underline" href={portActivity?.source_url ?? "https://portwatch.imf.org"} target="_blank" rel="noreferrer">
            {portActivity?.source ?? "IMF PortWatch"}
          </a>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <div className="overflow-hidden rounded-md border border-light-border bg-white shadow-sm dark:border-dark-border dark:bg-dark-card">
          <div className="border-b border-light-border bg-light-elevated p-3.5 dark:border-dark-border dark:bg-dark-surface">
            <h3 className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-light-text-primary dark:text-dark-text-primary">
              <Activity className="h-4 w-4" /> Plant time-to-line-stop (last plan)
            </h3>
            <p className="text-[11px] text-light-text-muted dark:text-dark-text-muted">
              Model output. Days of cover is a model parameter; plant inventories are not published.
            </p>
          </div>
          {lineStopForecast.length === 0 ? (
            <div className="p-6 text-center text-[12.5px] text-ink-muted">
              No plan yet. Sync feeds or select an event, then run a plan.
            </div>
          ) : (
            <table className="w-full border-collapse text-left text-xs">
              <thead>
                <tr className="border-b border-light-border text-[10px] font-bold uppercase tracking-wider text-light-text-muted dark:border-dark-border">
                  <th className="px-3 py-2.5">Plant</th>
                  <th className="px-3 py-2.5 text-right">Cover</th>
                  <th className="px-3 py-2.5 text-right">Delay</th>
                  <th className="px-3 py-2.5 text-right">Margin</th>
                  <th className="px-3 py-2.5 text-center">Risk</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-light-border dark:divide-dark-border">
                {[...lineStopForecast]
                  .sort((a, b) => b.line_stop_risk - a.line_stop_risk)
                  .map((row) => {
                    const pct = Math.round(row.line_stop_risk * 100);
                    return (
                      <tr key={row.plant_id}>
                        <td className="px-3 py-2">
                          <div className="font-semibold">{row.plant_name || entityName(row.plant_id)}</div>
                          <div className="font-mono text-[10px] text-ink-muted">{row.plant_id}</div>
                        </td>
                        <td className="px-3 py-2 text-right font-mono">{row.days_of_cover.toFixed(1)}d</td>
                        <td className="px-3 py-2 text-right font-mono">+{row.expected_delay_days.toFixed(1)}d</td>
                        <td className="px-3 py-2 text-right font-mono font-bold">{row.time_to_line_stop_days.toFixed(1)}d</td>
                        <td className="px-3 py-2 text-center">
                          <span
                            className={`rounded-full px-2 py-0.5 font-mono text-[10px] font-bold ${
                              row.critical || pct >= 50
                                ? "bg-rose-100 text-rose-800"
                                : pct >= 25
                                ? "bg-amber-100 text-amber-800"
                                : "bg-emerald-100 text-emerald-800"
                            }`}
                          >
                            {pct}%
                          </span>
                        </td>
                      </tr>
                    );
                  })}
              </tbody>
            </table>
          )}
        </div>

        <div className="overflow-hidden rounded-md border border-light-border bg-white shadow-sm dark:border-dark-border dark:bg-dark-card">
          <div className="border-b border-light-border bg-light-elevated p-3.5 dark:border-dark-border dark:bg-dark-surface">
            <h3 className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-light-text-primary dark:text-dark-text-primary">
              <CloudRain className="h-4 w-4" /> Weather forecast at network nodes
            </h3>
            <p className="text-[11px] text-light-text-muted dark:text-dark-text-muted">
              Open-Meteo forecast for the next day, wettest first. Refreshed by Sync feeds.
            </p>
          </div>
          {weather.length === 0 ? (
            <div className="p-6 text-center text-[12.5px] text-ink-muted">Sync feeds to load live forecasts.</div>
          ) : (
            <div className="max-h-[360px] overflow-y-auto">
              <table className="w-full border-collapse text-left text-xs">
                <thead className="sticky top-0 bg-white dark:bg-dark-card">
                  <tr className="border-b border-light-border text-[10px] font-bold uppercase tracking-wider text-light-text-muted dark:border-dark-border">
                    <th className="px-3 py-2.5">Node</th>
                    <th className="px-3 py-2.5 text-right">Rain</th>
                    <th className="px-3 py-2.5 text-right">Wind</th>
                    <th className="px-3 py-2.5 text-center">Level</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-light-border dark:divide-dark-border">
                  {[...weather]
                    .sort((a, b) => b.rain_mm - a.rain_mm || b.wind_kmh - a.wind_kmh)
                    .map((w) => (
                      <tr key={w.entity_id}>
                        <td className="px-3 py-2">
                          <div className="font-semibold">{w.name}</div>
                          <div className="text-[10px] text-ink-muted">
                            {w.region} · {w.obs_date}
                          </div>
                        </td>
                        <td className="px-3 py-2 text-right font-mono">{w.rain_mm.toFixed(1)} mm</td>
                        <td className="px-3 py-2 text-right font-mono">{w.wind_kmh.toFixed(0)} km/h</td>
                        <td className="px-3 py-2 text-center font-mono text-[10px] font-bold">{w.alert_color}</td>
                      </tr>
                    ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

export default ForecastingView;
