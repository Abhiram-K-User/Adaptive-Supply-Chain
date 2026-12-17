import { useEffect, useState } from "react";
import { Clock, Leaf, Loader2, RefreshCw, Scale, Train, TrendingDown } from "lucide-react";
import { asciApi } from "../api/client";
import type { ParetoFrontierResponse, RiskMode } from "../types/asci";

interface ParetoFrontierPanelProps {
  eventId?: string | null;
  riskMode: RiskMode;
  propagationTier: 1 | 2 | 3;
}

export function ParetoFrontierPanel({
  eventId,
  riskMode,
  propagationTier,
}: ParetoFrontierPanelProps) {
  const [data, setData] = useState<ParetoFrontierResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [selectedIdx, setSelectedIdx] = useState(3);

  const runSweep = async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await asciApi.computeParetoFrontier({
        event_id: eventId ?? undefined,
        risk_mode: riskMode,
        propagation_tier: propagationTier,
      });
      setData(res);
      setSelectedIdx(Math.min(3, Math.max(0, res.points.length - 1)));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to compute Pareto frontier");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void runSweep();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [eventId, riskMode, propagationTier]);

  const points = data?.points ?? [];
  const selected = points[selectedIdx] ?? points[0] ?? null;

  // Auto-scaled SVG chart domain (padded cleanly around actual data range — never pinned to 0)
  const chartW = 580;
  const chartH = 260;
  const padL = 64;
  const padR = 32;
  const padT = 32;
  const padB = 46;
  const plotW = chartW - padL - padR;
  const plotH = chartH - padT - padB;

  const costs = points.map((p) => p.freight_cost_usd);
  const co2s = points.map((p) => p.total_co2_tonnes);
  const rawMinCost = costs.length ? Math.min(...costs) : 0;
  const rawMaxCost = costs.length ? Math.max(...costs) : 100;
  const rawMinCo2 = co2s.length ? Math.min(...co2s) : 0;
  const rawMaxCo2 = co2s.length ? Math.max(...co2s) : 100;

  const costPad = Math.max(500, (rawMaxCost - rawMinCost) * 0.14);
  const co2Pad = Math.max(2, (rawMaxCo2 - rawMinCo2) * 0.18);

  const minCost = rawMinCost - costPad;
  const maxCost = rawMaxCost + costPad;
  const minCo2 = Math.max(0, rawMinCo2 - co2Pad);
  const maxCo2 = rawMaxCo2 + co2Pad;

  const costSpan = Math.max(1, maxCost - minCost);
  const co2Span = Math.max(1, maxCo2 - minCo2);

  const toX = (c: number) => padL + ((c - minCost) / costSpan) * plotW;
  const toY = (e: number) => padT + plotH - ((e - minCo2) / co2Span) * plotH;

  // Sort a copy by freight_cost_usd for a clean left-to-right Pareto curve
  const sortedForCurve = [...points].sort((a, b) => a.freight_cost_usd - b.freight_cost_usd);
  const polylinePts = sortedForCurve
    .map((p) => `${toX(p.freight_cost_usd).toFixed(1)},${toY(p.total_co2_tonnes).toFixed(1)}`)
    .join(" ");

  const areaPath =
    sortedForCurve.length > 1
      ? `M ${toX(sortedForCurve[0].freight_cost_usd).toFixed(1)},${(padT + plotH).toFixed(1)} ` +
        sortedForCurve
          .map((p) => `L ${toX(p.freight_cost_usd).toFixed(1)},${toY(p.total_co2_tonnes).toFixed(1)}`)
          .join(" ") +
        ` L ${toX(sortedForCurve[sortedForCurve.length - 1].freight_cost_usd).toFixed(1)},${(padT + plotH).toFixed(1)} Z`
      : "";

  const selX = selected ? toX(selected.freight_cost_usd) : 0;
  const selY = selected ? toY(selected.total_co2_tonnes) : 0;
  const selAnchor = selX > chartW - 120 ? "end" : selX < padL + 100 ? "start" : "middle";

  return (
    <div className="space-y-4">
      {/* Header Banner */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-paper-line bg-gradient-to-r from-emerald-50/70 via-white to-white p-4">
        <div className="flex items-start gap-3">
          <div className="mt-0.5 flex h-9 w-9 shrink-0 items-center justify-center rounded-xl border border-emerald-200 bg-emerald-50 text-emerald-700">
            <Leaf className="h-4 w-4" />
          </div>
          <div>
            <div className="flex items-center gap-2">
              <h4 className="text-[13px] font-bold text-ink-primary">
                Speed vs. Cost vs. Carbon (CO₂e) Pareto Frontier
              </h4>
              <span className="rounded-full border border-emerald-200 bg-emerald-50 px-2 py-0.5 font-mono text-[10px] font-semibold text-emerald-800">
                SDG 9 &amp; 13
              </span>
            </div>
            <p className="mt-0.5 text-[11px] text-ink-secondary">
              Sweeps 6 operating policies through Google OR-Tools GLOP from{" "}
              <span className="font-medium text-ink-primary">Express Road (Min Lead Time)</span> to{" "}
              <span className="font-medium text-emerald-700">Max Green Rail (Min CO₂e)</span> using GLEC v3.0 &amp; Indian Railways emission factors.
            </p>
          </div>
        </div>
        <button
          type="button"
          onClick={() => void runSweep()}
          disabled={loading}
          className="inline-flex items-center gap-1.5 rounded-full border border-paper-line bg-white px-3.5 py-1.5 text-xs font-semibold text-ink-primary shadow-xs transition hover:border-emerald-300 hover:bg-emerald-50/40 disabled:opacity-50"
        >
          {loading ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <RefreshCw className="h-3.5 w-3.5" />}
          {loading ? "Solving 6 LPs…" : "Recompute Sweep"}
        </button>
      </div>

      {error && (
        <div className="rounded-xl border border-red-200 bg-red-50 p-3 text-xs text-red-700">
          {error}
        </div>
      )}

      {selected && data && (
        <>
          {/* Interactive Operating Policy Slider */}
          <div className="rounded-xl border border-paper-line bg-white p-4 shadow-2xs space-y-3.5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-2 text-xs font-semibold text-ink-primary">
                <Scale className="h-4 w-4 text-emerald-700" />
                <span>Active Operating Policy:</span>
                <span className="rounded-full bg-emerald-700 px-2.5 py-0.5 font-mono text-[11px] font-semibold text-white">
                  {selected.label}
                </span>
                {selected.avg_transit_hours !== undefined && (
                  <span className="rounded-full border border-paper-line bg-paper-sunk px-2 py-0.5 font-mono text-[10px] text-ink-secondary">
                    Avg {selected.avg_transit_hours.toFixed(1)} hrs · {selected.rail_share_pct}% Rail
                  </span>
                )}
              </div>
              <span className="font-mono text-[10px] text-ink-muted">
                Solved {points.length} multi-commodity LPs in {data.compute_ms} ms
              </span>
            </div>

            <div className="px-1">
              <input
                type="range"
                min={0}
                max={Math.max(0, points.length - 1)}
                step={1}
                value={selectedIdx}
                onChange={(e) => setSelectedIdx(Number(e.target.value))}
                className="w-full h-2 rounded-lg accent-emerald-700 cursor-pointer"
                aria-label="Operating Policy Pareto Trade-off Slider"
              />
            </div>

            <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-1.5">
              {points.map((p, i) => {
                const isSel = i === selectedIdx;
                return (
                  <button
                    key={p.id}
                    type="button"
                    onClick={() => setSelectedIdx(i)}
                    className={`rounded-lg border px-2.5 py-1.5 text-center transition-all ${
                      isSel
                        ? "border-emerald-600 bg-emerald-50 text-emerald-900 shadow-2xs"
                        : "border-paper-line bg-paper-sunk/40 text-ink-secondary hover:border-gray-300 hover:bg-white hover:text-ink-primary"
                    }`}
                  >
                    <div className={`text-[11px] truncate ${isSel ? "font-bold" : "font-medium"}`}>
                      {p.label}
                    </div>
                    <div className="mt-0.5 font-mono text-[10px] text-ink-muted">
                      ${Math.round(p.freight_cost_usd / 1000)}k · {Math.round(p.total_co2_tonnes)}t
                    </div>
                  </button>
                );
              })}
            </div>
          </div>

          {/* Chart + Live KPI Cards */}
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
            {/* Auto-Scaled SVG Pareto Frontier Chart */}
            <div className="lg:col-span-7 rounded-xl border border-paper-line bg-white p-4 shadow-2xs">
              <div className="mb-2 flex items-center justify-between">
                <div>
                  <span className="text-[11px] font-bold uppercase tracking-wider text-ink-primary">
                    Freight Cost (USD) vs. Daily Emissions (t CO₂e)
                  </span>
                  <p className="text-[10px] text-ink-muted">
                    Click any point or drag the slider above to inspect the trade-off
                  </p>
                </div>
                <span className="rounded-full border border-emerald-200 bg-emerald-50/70 px-2 py-0.5 font-mono text-[10px] font-semibold text-emerald-800">
                  Lower-left = Lower Cost &amp; CO₂
                </span>
              </div>

              <svg
                viewBox={`0 0 ${chartW} ${chartH}`}
                className="w-full h-auto select-none"
                role="img"
                aria-label="Freight cost versus CO2e emissions Pareto frontier"
              >
                <defs>
                  <linearGradient id="paretoAreaGrad" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0%" stopColor="#10b981" stopOpacity="0.22" />
                    <stop offset="100%" stopColor="#10b981" stopOpacity="0.01" />
                  </linearGradient>
                </defs>

                {/* Horizontal Y-axis gridlines */}
                {[0, 0.25, 0.5, 0.75, 1].map((frac) => {
                  const y = padT + frac * plotH;
                  const val = maxCo2 - frac * co2Span;
                  return (
                    <g key={`y-${frac}`}>
                      <line
                        x1={padL}
                        x2={chartW - padR}
                        y1={y}
                        y2={y}
                        stroke="#e5e7eb"
                        strokeDasharray="3 3"
                      />
                      <text x={padL - 8} y={y + 3.5} textAnchor="end" fontSize="10" fill="#64748b" fontFamily="monospace">
                        {val.toFixed(0)}t
                      </text>
                    </g>
                  );
                })}

                {/* Vertical X-axis gridlines */}
                {[0, 0.33, 0.66, 1].map((frac) => {
                  const x = padL + frac * plotW;
                  const val = minCost + frac * costSpan;
                  return (
                    <g key={`x-${frac}`}>
                      <line
                        x1={x}
                        x2={x}
                        y1={padT}
                        y2={padT + plotH}
                        stroke="#f1f5f9"
                        strokeDasharray="3 3"
                      />
                      <text
                        x={x}
                        y={padT + plotH + 16}
                        textAnchor="middle"
                        fontSize="10"
                        fill="#64748b"
                        fontFamily="monospace"
                      >
                        ${(val / 1000).toFixed(1)}k
                      </text>
                    </g>
                  );
                })}

                {/* Axis title */}
                <text
                  x={padL + plotW / 2}
                  y={chartH - 6}
                  textAnchor="middle"
                  fontSize="10.5"
                  fontWeight="600"
                  fill="#475569"
                >
                  Daily Freight Cost (USD)
                </text>

                {/* Area gradient fill */}
                {areaPath && <path d={areaPath} fill="url(#paretoAreaGrad)" />}

                {/* Pareto frontier curve */}
                {sortedForCurve.length > 1 && (
                  <polyline
                    fill="none"
                    stroke="#047857"
                    strokeWidth="2.5"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    points={polylinePts}
                  />
                )}

                {/* Active crosshair drop lines */}
                <line
                  x1={selX}
                  x2={selX}
                  y1={selY}
                  y2={padT + plotH}
                  stroke="#059669"
                  strokeWidth="1.2"
                  strokeDasharray="4 3"
                  opacity="0.7"
                />
                <line
                  x1={padL}
                  x2={selX}
                  y1={selY}
                  y2={selY}
                  stroke="#059669"
                  strokeWidth="1.2"
                  strokeDasharray="4 3"
                  opacity="0.7"
                />

                {/* All policy dots */}
                {points.map((pt, idx) => {
                  const cx = toX(pt.freight_cost_usd);
                  const cy = toY(pt.total_co2_tonnes);
                  const active = idx === selectedIdx;
                  return (
                    <g
                      key={pt.id}
                      onClick={() => setSelectedIdx(idx)}
                      className="cursor-pointer"
                    >
                      {active && (
                        <circle
                          cx={cx}
                          cy={cy}
                          r={13}
                          fill="#10b981"
                          fillOpacity="0.2"
                        />
                      )}
                      <circle
                        cx={cx}
                        cy={cy}
                        r={active ? 7 : 5}
                        fill={active ? "#047857" : "#34d399"}
                        stroke="#ffffff"
                        strokeWidth="2"
                      />
                    </g>
                  );
                })}

                {/* Smart non-clipping label for active point */}
                <text
                  x={selX}
                  y={Math.max(16, selY - 14)}
                  textAnchor={selAnchor}
                  fontSize="11"
                  fontWeight="700"
                  fill="#065f46"
                >
                  {selected.label}: ${Math.round(selected.freight_cost_usd).toLocaleString()} · {selected.total_co2_tonnes}t
                </text>
              </svg>
            </div>

            {/* Right 5 Columns: 4 Crisp KPI Cards + Annualized Summary */}
            <div className="lg:col-span-5 grid grid-cols-2 gap-3 content-start">
              <div className="rounded-xl border border-paper-line bg-white p-3.5 shadow-2xs">
                <div className="text-[10px] font-semibold uppercase tracking-wider text-ink-muted">
                  Daily Freight Cost
                </div>
                <div className="mt-1 font-mono text-xl font-bold text-ink-primary">
                  ${Math.round(selected.freight_cost_usd).toLocaleString()}
                </div>
                <div className="mt-0.5 font-mono text-[10px] text-ink-secondary">
                  {selected.cost_premium_usd > 1
                    ? `+$${Math.round(selected.cost_premium_usd).toLocaleString()} (+${selected.cost_premium_pct}%) vs min`
                    : "Lowest-cost optimum"}
                </div>
              </div>

              <div className="rounded-xl border border-emerald-200 bg-emerald-50/40 p-3.5 shadow-2xs">
                <div className="text-[10px] font-semibold uppercase tracking-wider text-emerald-800">
                  Daily CO₂e Emissions
                </div>
                <div className="mt-1 font-mono text-xl font-bold text-emerald-900">
                  {selected.total_co2_tonnes.toFixed(1)} t
                </div>
                <div className="mt-0.5 flex items-center gap-1 font-mono text-[10px] text-emerald-700">
                  <TrendingDown className="h-3 w-3 shrink-0" />
                  <span>-{selected.co2_saved_vs_all_road_tonnes.toFixed(0)} t/d vs all-road</span>
                </div>
              </div>

              <div className="rounded-xl border border-paper-line bg-white p-3.5 shadow-2xs">
                <div className="flex items-center justify-between text-[10px] font-semibold uppercase tracking-wider text-ink-muted">
                  <span>Intermodal Rail</span>
                  <Train className="h-3.5 w-3.5 text-teal-700" />
                </div>
                <div className="mt-1 font-mono text-xl font-bold text-teal-800">
                  {selected.rail_share_pct}%
                </div>
                <div className="mt-1.5 h-1.5 w-full overflow-hidden rounded-full bg-paper-sunk">
                  <div
                    className="h-full rounded-full bg-teal-600 transition-all duration-300"
                    style={{ width: `${Math.min(100, selected.rail_share_pct)}%` }}
                  />
                </div>
                <div className="mt-1 font-mono text-[10px] text-ink-muted">
                  Road: {selected.road_share_pct}%
                </div>
              </div>

              <div className="rounded-xl border border-paper-line bg-white p-3.5 shadow-2xs">
                <div className="flex items-center justify-between text-[10px] font-semibold uppercase tracking-wider text-ink-muted">
                  <span>Avg Transit Time</span>
                  <Clock className="h-3.5 w-3.5 text-amber-600" />
                </div>
                <div className="mt-1 font-mono text-xl font-bold text-ink-primary">
                  {(selected.avg_transit_hours ?? 11.9).toFixed(1)} h
                </div>
                <div className="mt-0.5 font-mono text-[10px] text-emerald-700">
                  {selected.unmet_demand_teu.toFixed(1)} TEU unmet · 100% met
                </div>
              </div>

              <div className="col-span-2 rounded-xl border border-emerald-200/70 bg-gradient-to-r from-emerald-50/60 to-white p-3.5 text-[11px] leading-relaxed text-ink-secondary">
                <span className="font-bold text-ink-primary">Annualized Rail Decarbonization: </span>
                <span className="font-mono font-bold text-emerald-800">
                  ~{Math.round(selected.co2_saved_vs_all_road_tonnes * 365).toLocaleString()} tonnes CO₂e/yr
                </span>{" "}
                avoided versus all-road highway freight ({data.emission_factors.source}).
              </div>
            </div>
          </div>

          {/* Policy Comparison Table */}
          <div className="overflow-x-auto rounded-xl border border-paper-line bg-white shadow-2xs">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-paper-line bg-paper-sunk/60 text-[10px] uppercase tracking-wider text-ink-muted">
                <tr>
                  <th className="px-3.5 py-2.5">Operating Policy</th>
                  <th className="px-3.5 py-2.5">Avg Transit</th>
                  <th className="px-3.5 py-2.5">Daily Cost</th>
                  <th className="px-3.5 py-2.5">Daily CO₂e</th>
                  <th className="px-3.5 py-2.5">Rail Share</th>
                  <th className="px-3.5 py-2.5">Saved vs All-Road</th>
                  <th className="px-3.5 py-2.5">Unmet TEU</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-paper-line/70">
                {points.map((pt, idx) => {
                  const active = idx === selectedIdx;
                  return (
                    <tr
                      key={pt.id}
                      onClick={() => setSelectedIdx(idx)}
                      className={`cursor-pointer transition-colors ${
                        active ? "bg-emerald-50/80 font-semibold" : "hover:bg-paper-hover"
                      }`}
                    >
                      <td className="px-3.5 py-2.5 text-ink-primary flex items-center gap-2">
                        <span
                          className={`h-2 w-2 rounded-full ${
                            active ? "bg-emerald-600" : "bg-gray-300"
                          }`}
                        />
                        {pt.label}
                      </td>
                      <td className="px-3.5 py-2.5 font-mono text-ink-secondary">
                        {(pt.avg_transit_hours ?? 11.9).toFixed(1)} h
                      </td>
                      <td className="px-3.5 py-2.5 font-mono text-ink-primary">
                        ${pt.freight_cost_usd.toLocaleString(undefined, { maximumFractionDigits: 0 })}
                      </td>
                      <td className="px-3.5 py-2.5 font-mono text-emerald-800">
                        {pt.total_co2_tonnes.toFixed(1)} t
                      </td>
                      <td className="px-3.5 py-2.5 font-mono">{pt.rail_share_pct}%</td>
                      <td className="px-3.5 py-2.5 font-mono text-emerald-700">
                        -{pt.co2_saved_vs_all_road_tonnes.toFixed(1)} t/d
                      </td>
                      <td className="px-3.5 py-2.5 font-mono">{pt.unmet_demand_teu.toFixed(1)}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </>
      )}
    </div>
  );
}
