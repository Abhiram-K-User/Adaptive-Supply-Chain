import { useMemo, useState } from "react";
import { Activity, CloudRain, Ship } from "lucide-react";
import { ConformalForecastChart, TrendAreaChart } from "./charts/Charts";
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
  const activeForecastPort =
    (selectedPort !== "ALL" ? ports.find((p) => p.id === selectedPort) : null) ??
    ports.find((p) => (p.forecast?.points?.length ?? 0) > 0) ??
    null;
  const activeForecast = activeForecastPort?.forecast ?? null;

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

      <div className="card p-5">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-paper-line pb-3">
          <div>
            <h3 className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-ink-primary">
              <Ship className="h-4 w-4 text-olive-600" /> Port activity (measured)
            </h3>
            <p className="text-[11.5px] text-ink-muted">
              Daily vessel calls from IMF PortWatch against the 90-day mean recorded when the network was built.
            </p>
          </div>
          <select
            value={selectedPort}
            onChange={(e) => setSelectedPort(e.target.value)}
            className="h-8 rounded-full border border-paper-line bg-paper-elevated px-3 text-xs text-ink-primary focus:outline-none"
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
              primary="B"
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

      {activeForecast && activeForecast.points.length > 0 && (
        <div className="card overflow-hidden">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-paper-line bg-paper-elevated p-4">
            <div>
              <h3 className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-ink-primary">
                <Ship className="h-4 w-4 text-olive-600" /> 7-day vessel-call forecast · {activeForecastPort?.name}
              </h3>
              <p className="text-[11.5px] text-ink-muted">
                {activeForecast.method.startsWith("seasonal") ? "Weekly-seasonal Holt-Winters" : "Exponential smoothing"} over{" "}
                {activeForecast.observation_count} PortWatch days.{" "}
                {activeForecast.coverage_guaranteed
                  ? `90% split-conformal band from ${activeForecast.calibration_size} held-out residuals (guarantee holds one day ahead).`
                  : `Band is a residual interval: only ${activeForecast.calibration_size ?? 0} out-of-sample residuals, so no 90% coverage guarantee yet.`}
              </p>
            </div>
            <span className="rounded-full border border-paper-line bg-paper-card px-2.5 py-0.5 font-mono text-[10.5px] text-ink-secondary">
              {activeForecast.method} · σ={activeForecast.residual_std.toFixed(2)} · q90={activeForecast.conformal_q90.toFixed(2)}
            </span>
          </div>
          <div className="border-b border-paper-line p-4">
            <ConformalForecastChart
              observed={(activeForecastPort?.series ?? []).slice(-14)}
              forecast={activeForecast.points}
              height={220}
            />
          </div>
          <div className="overflow-x-auto">
            <table className="w-full border-collapse text-left text-xs">
              <thead>
                <tr className="border-b border-paper-line text-[10px] font-semibold uppercase tracking-wider text-ink-muted">
                  <th className="px-4 py-2">Date</th>
                  <th className="px-4 py-2 text-right">Predicted Calls</th>
                  <th className="px-4 py-2 text-right">90% Conformal Band</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-paper-line">
                {activeForecast.points.map((pt) => (
                  <tr key={pt.date} className="hover:bg-paper-hover/60">
                    <td className="px-4 py-1.5 font-mono">{pt.date}</td>
                    <td className="px-4 py-1.5 text-right font-mono font-semibold">{pt.predicted_calls.toFixed(2)}</td>
                    <td className="px-4 py-1.5 text-right font-mono text-ink-muted">
                      [{pt.lower_90.toFixed(2)} – {pt.upper_90.toFixed(2)}]
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <div className="card overflow-hidden">
          <div className="border-b border-paper-line bg-paper-elevated p-4">
            <h3 className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-ink-primary">
              <Activity className="h-4 w-4 text-olive-600" /> Plant time-to-line-stop (last plan)
            </h3>
            <p className="text-[11.5px] text-ink-muted">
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
                <tr className="border-b border-paper-line text-[10px] font-semibold uppercase tracking-wider text-ink-muted">
                  <th className="px-3 py-2.5">Plant</th>
                  <th className="px-3 py-2.5 text-right">Cover</th>
                  <th className="px-3 py-2.5 text-right">Delay</th>
                  <th className="px-3 py-2.5 text-right">Margin</th>
                  <th className="px-3 py-2.5 text-center">Risk</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-paper-line">
                {[...lineStopForecast]
                  .sort((a, b) => b.line_stop_risk - a.line_stop_risk)
                  .map((row) => {
                    const pct = Math.round(row.line_stop_risk * 100);
                    return (
                      <tr key={row.plant_id} className="hover:bg-paper-hover/60">
                        <td className="px-3 py-2">
                          <div className="font-semibold text-ink-primary">{row.plant_name || entityName(row.plant_id)}</div>
                          <div className="font-mono text-[10px] text-ink-muted">{row.plant_id}</div>
                        </td>
                        <td className="px-3 py-2 text-right font-mono">{row.days_of_cover.toFixed(1)}d</td>
                        <td className="px-3 py-2 text-right font-mono">+{row.expected_delay_days.toFixed(1)}d</td>
                        <td className="px-3 py-2 text-right font-mono font-bold">{row.time_to_line_stop_days.toFixed(1)}d</td>
                        <td className="px-3 py-2 text-center">
                          <span
                            className={`rounded-full px-2 py-0.5 font-mono text-[10px] font-semibold ${
                              row.critical || pct >= 50
                                ? "bg-brick-soft text-brick"
                                : pct >= 25
                                ? "bg-ochre-soft text-ochre"
                                : "bg-moss-soft text-moss"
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

        <div className="card overflow-hidden">
          <div className="border-b border-paper-line bg-paper-elevated p-4">
            <h3 className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-ink-primary">
              <CloudRain className="h-4 w-4 text-olive-600" /> Weather forecast at network nodes
            </h3>
            <p className="text-[11.5px] text-ink-muted">
              Open-Meteo forecast for the next day, wettest first. Refreshed by Sync feeds.
            </p>
          </div>
          {weather.length === 0 ? (
            <div className="p-6 text-center text-[12.5px] text-ink-muted">Sync feeds to load live forecasts.</div>
          ) : (
            <div className="max-h-[360px] overflow-y-auto">
              <table className="w-full border-collapse text-left text-xs">
                <thead className="sticky top-0 bg-paper-card">
                  <tr className="border-b border-paper-line text-[10px] font-semibold uppercase tracking-wider text-ink-muted">
                    <th className="px-3 py-2.5">Node</th>
                    <th className="px-3 py-2.5 text-right">Rain</th>
                    <th className="px-3 py-2.5 text-right">Wind</th>
                    <th className="px-3 py-2.5 text-center">Level</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-paper-line">
                  {[...weather]
                    .sort((a, b) => b.rain_mm - a.rain_mm || b.wind_kmh - a.wind_kmh)
                    .map((w) => (
                      <tr key={w.entity_id} className="hover:bg-paper-hover/60">
                        <td className="px-3 py-2">
                          <div className="font-semibold text-ink-primary">{w.name}</div>
                          <div className="text-[10px] text-ink-muted">
                            {w.region} · {w.obs_date}
                          </div>
                        </td>
                        <td className="px-3 py-2 text-right font-mono">{w.rain_mm.toFixed(1)} mm</td>
                        <td className="px-3 py-2 text-right font-mono">{w.wind_kmh.toFixed(0)} km/h</td>
                        <td className="px-3 py-2 text-center font-mono text-[10px] font-semibold">{w.alert_color}</td>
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
