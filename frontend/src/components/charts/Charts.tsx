import { useEffect, useMemo, useState, type ReactNode } from "react";
import { chart, ink, reference as referenceColor, series, surface } from "../../theme";

/*
 * Chart primitives. Mark specs follow one system everywhere:
 * solid 1px gridlines one step off the surface, 2px lines, 10% area wash,
 * >= 8px end-dots with a 2px surface ring, text in ink tokens (never the series colour),
 * a crosshair tooltip, and a table view for every chart.
 */

// ---------------------------------------------------------------------------
// Shared helpers
// ---------------------------------------------------------------------------

/** Width of the element in CSS pixels, so SVG text renders at its stated size. */
function useMeasuredWidth(fallback: number) {
  const [el, setEl] = useState<HTMLDivElement | null>(null);
  const [width, setWidth] = useState(fallback);
  useEffect(() => {
    if (!el) return;
    const update = () => setWidth(Math.max(280, Math.round(el.getBoundingClientRect().width)));
    update();
    const observer = new ResizeObserver(update);
    observer.observe(el);
    return () => observer.disconnect();
  }, [el]);
  return [setEl, width] as const;
}

/** Round axis ticks (1, 2, 2.5, 5 × 10^n) covering [min, max]. */
export function niceTicks(min: number, max: number, count = 4): number[] {
  if (!Number.isFinite(min) || !Number.isFinite(max)) return [0, 1];
  if (max <= min) max = min + 1;
  const rawStep = (max - min) / count;
  const mag = 10 ** Math.floor(Math.log10(rawStep));
  const norm = rawStep / mag;
  const step = (norm <= 1 ? 1 : norm <= 2 ? 2 : norm <= 2.5 ? 2.5 : norm <= 5 ? 5 : 10) * mag;
  const start = Math.floor(min / step) * step;
  const end = Math.ceil(max / step) * step;
  const ticks: number[] = [];
  for (let v = start; v <= end + step / 2; v += step) ticks.push(Number(v.toFixed(10)));
  return ticks;
}

/** 950 · 1,284 · 12.9K · 4.2M; one decimal under 10 when needed. */
export function formatCompact(v: number): string {
  const abs = Math.abs(v);
  if (abs >= 1e6) return `${(v / 1e6).toFixed(abs >= 1e7 ? 0 : 1)}M`;
  if (abs >= 1e4) return `${(v / 1e3).toFixed(abs >= 1e5 ? 0 : 1)}K`;
  if (abs >= 10 || Number.isInteger(v)) return Math.round(v).toLocaleString();
  return v.toFixed(1);
}

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** "2026-12-04" or "12-04" → "Dec 4"; anything else passes through. */
export function formatDateLabel(label: string): string {
  const m = /^(?:\d{4}-)?(\d{2})-(\d{2})$/.exec(label);
  if (!m) return label;
  const month = Number(m[1]);
  const day = Number(m[2]);
  return month >= 1 && month <= 12 ? `${MONTHS[month - 1]} ${day}` : label;
}

/** Indices for at most `max` evenly spaced x labels, always including the last. */
function labelIndices(n: number, max: number): Set<number> {
  const out = new Set<number>();
  if (n <= 0) return out;
  const step = Math.max(1, Math.ceil(n / max));
  for (let i = 0; i < n; i += step) out.add(i);
  // Drop the label just before the last one if they would collide.
  const last = n - 1;
  if (!out.has(last)) {
    if (last - Math.max(...out) < step / 2) out.delete(Math.max(...out));
    out.add(last);
  }
  return out;
}

function LegendItem({ swatch, label }: { swatch: ReactNode; label: string }) {
  return (
    <span className="inline-flex items-center gap-1.5 text-[12px] text-ink-secondary">
      {swatch}
      {label}
    </span>
  );
}

const lineSwatch = (color: string, dashed = false) => (
  <svg width="16" height="8" aria-hidden="true">
    <line x1="1" y1="4" x2="15" y2="4" stroke={color} strokeWidth="2" strokeLinecap="round" strokeDasharray={dashed ? "3 3" : undefined} />
  </svg>
);

const fillSwatch = (color: string, opacity = 1) => (
  <span className="inline-block h-2.5 w-2.5 rounded-[3px]" style={{ backgroundColor: color, opacity }} aria-hidden="true" />
);

/** Legend + "Table" toggle row shared by the plot charts. */
function ChartHeader({
  legend,
  showTable,
  onToggleTable,
}: {
  legend: ReactNode;
  showTable: boolean;
  onToggleTable: () => void;
}) {
  return (
    <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-1">{legend}</div>
      <button
        type="button"
        onClick={onToggleTable}
        className="rounded-md px-2 py-0.5 text-[12px] font-medium text-ink-muted transition-colors hover:bg-paper-hover hover:text-ink-primary"
        aria-pressed={showTable}
      >
        {showTable ? "Show chart" : "Table view"}
      </button>
    </div>
  );
}

function Tooltip({
  x,
  containerWidth,
  title,
  rows,
}: {
  x: number;
  containerWidth: number;
  title: string;
  rows: { swatch: ReactNode; label: string; value: string }[];
}) {
  const flip = x > containerWidth * 0.62;
  return (
    <div
      className="pointer-events-none absolute top-2 z-10 min-w-[150px] rounded-lg border border-paper-line bg-white px-3 py-2 shadow-elevated"
      style={flip ? { right: containerWidth - x + 12 } : { left: x + 12 }}
      role="presentation"
    >
      <div className="mb-1 text-[11px] font-medium text-ink-muted">{title}</div>
      <div className="space-y-0.5">
        {rows.map((r) => (
          <div key={r.label} className="flex items-center justify-between gap-4 text-[12px]">
            <span className="inline-flex items-center gap-1.5 text-ink-secondary">
              {r.swatch}
              {r.label}
            </span>
            <span className="tabular font-semibold text-ink-primary">{r.value}</span>
          </div>
        ))}
      </div>
    </div>
  );
}

function DataTable({ head, rows }: { head: string[]; rows: (string | number)[][] }) {
  return (
    <div className="max-h-[260px] overflow-auto rounded-lg border border-paper-line">
      <table className="w-full text-left text-[12px]">
        <thead className="sticky top-0 bg-paper-sunk">
          <tr>
            {head.map((h, i) => (
              <th key={h} className={`px-3 py-2 font-medium text-ink-muted ${i > 0 ? "text-right" : ""}`}>
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-paper-line">
          {rows.map((r, ri) => (
            <tr key={ri}>
              {r.map((c, ci) => (
                <td key={ci} className={`px-3 py-1.5 text-ink-secondary ${ci > 0 ? "text-right text-ink-primary" : ""}`}>
                  {c}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function EmptyChart({ height, message }: { height: number; message: string }) {
  return (
    <div className="flex items-center justify-center text-[13px] text-ink-muted" style={{ height }}>
      {message}
    </div>
  );
}

// ---------------------------------------------------------------------------
// 1. Trend chart: one emphasised series (line + area) against a reference series
// ---------------------------------------------------------------------------
export interface TrendDataPoint {
  label: string;
  seriesA: number;
  seriesB: number;
}

interface TrendAreaChartProps {
  data: TrendDataPoint[];
  seriesAName?: string;
  seriesBName?: string;
  /** Which series is the measured data to emphasise; the other is drawn as a grey reference. */
  primary?: "A" | "B";
  height?: number;
  unit?: string;
}

export function TrendAreaChart({
  data,
  seriesAName = "Series A",
  seriesBName = "Series B",
  primary = "A",
  height = 220,
  unit = "",
}: TrendAreaChartProps) {
  const [hoverIndex, setHoverIndex] = useState<number | null>(null);
  const [showTable, setShowTable] = useState(false);
  const [surfaceRef, width] = useMeasuredWidth(640);

  if (!data || data.length < 2) {
    return <EmptyChart height={height} message="Not enough data points to draw a trend." />;
  }

  const pKey = primary === "A" ? "seriesA" : "seriesB";
  const rKey = primary === "A" ? "seriesB" : "seriesA";
  const pName = primary === "A" ? seriesAName : seriesBName;
  const rName = primary === "A" ? seriesBName : seriesAName;
  const color = series[0];

  const values = data.flatMap((d) => [d.seriesA, d.seriesB]).filter(Number.isFinite);
  const ticks = niceTicks(0, Math.max(1, ...values), 4);
  const yMax = ticks[ticks.length - 1];

  const pad = { top: 12, right: 64, bottom: 28, left: 40 };
  const plotW = Math.max(100, width - pad.left - pad.right);
  const plotH = Math.max(60, height - pad.top - pad.bottom);
  const x = (i: number) => pad.left + (i / (data.length - 1)) * plotW;
  const y = (v: number) => pad.top + plotH - (v / yMax) * plotH;

  const pPath = data.map((d, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(d[pKey]).toFixed(1)}`).join("");
  const rPath = data.map((d, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(d[rKey]).toFixed(1)}`).join("");
  const area = `${pPath}L${x(data.length - 1).toFixed(1)},${y(0)}L${x(0).toFixed(1)},${y(0)}Z`;
  const last = data[data.length - 1];
  const xLabels = labelIndices(data.length, Math.max(3, Math.floor(plotW / 90)));
  const fmt = (v: number) => `${formatCompact(v)}${unit ? ` ${unit}` : ""}`;

  // Keep end labels apart when the two series finish close together.
  let pLabelY = y(last[pKey]);
  let rLabelY = y(last[rKey]);
  if (Math.abs(pLabelY - rLabelY) < 14) {
    const mid = (pLabelY + rLabelY) / 2;
    const up = last[pKey] >= last[rKey];
    pLabelY = mid + (up ? -8 : 8);
    rLabelY = mid + (up ? 8 : -8);
  }

  const hovered = hoverIndex !== null ? data[hoverIndex] : null;

  return (
    <div className="w-full select-none">
      <ChartHeader
        legend={
          <>
            <LegendItem swatch={lineSwatch(color)} label={pName} />
            <LegendItem swatch={lineSwatch(referenceColor)} label={rName} />
          </>
        }
        showTable={showTable}
        onToggleTable={() => setShowTable((v) => !v)}
      />
      {showTable ? (
        <DataTable
          head={["Date", pName, rName]}
          rows={data.map((d) => [formatDateLabel(d.label), fmt(d[pKey]), fmt(d[rKey])])}
        />
      ) : (
        <div ref={surfaceRef} className="relative w-full">
          <svg
            width={width}
            height={height}
            viewBox={`0 0 ${width} ${height}`}
            className="block w-full overflow-visible"
            role="img"
            aria-label={`${pName} versus ${rName}, ${data.length} points`}
            onMouseLeave={() => setHoverIndex(null)}
          >
            {ticks.map((t) => (
              <g key={t}>
                <line x1={pad.left} x2={pad.left + plotW} y1={y(t)} y2={y(t)} stroke={t === 0 ? surface.lineStrong : chart.grid} strokeWidth={1} />
                <text x={pad.left - 8} y={y(t) + 4} textAnchor="end" fill={chart.axisText} fontSize={11} fontFamily={chart.font} className="tabular">
                  {formatCompact(t)}
                </text>
              </g>
            ))}

            <path d={area} fill={color} fillOpacity={0.1} />
            <path d={rPath} fill="none" stroke={referenceColor} strokeWidth={1.5} strokeLinejoin="round" strokeLinecap="round" />
            <path d={pPath} fill="none" stroke={color} strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" />

            {/* Direct end labels */}
            <circle cx={x(data.length - 1)} cy={y(last[pKey])} r={4} fill={color} stroke={surface.card} strokeWidth={2} />
            <text x={pad.left + plotW + 8} y={pLabelY + 4} fill={ink.primary} fontSize={12} fontWeight={600} fontFamily={chart.font}>
              {formatCompact(last[pKey])}
            </text>
            <text x={pad.left + plotW + 8} y={rLabelY + 4} fill={ink.muted} fontSize={11} fontFamily={chart.font}>
              {formatCompact(last[rKey])} avg
            </text>

            {data.map((d, i) =>
              xLabels.has(i) ? (
                <text
                  key={`x-${i}`}
                  x={x(i)}
                  y={height - 8}
                  textAnchor={i === 0 ? "start" : i === data.length - 1 ? "end" : "middle"}
                  fill={chart.axisText}
                  fontSize={11}
                  fontFamily={chart.font}
                >
                  {formatDateLabel(d.label)}
                </text>
              ) : null
            )}

            {hovered && hoverIndex !== null && (
              <g pointerEvents="none">
                <line x1={x(hoverIndex)} x2={x(hoverIndex)} y1={pad.top} y2={pad.top + plotH} stroke={surface.lineStrong} strokeWidth={1} />
                <circle cx={x(hoverIndex)} cy={y(hovered[rKey])} r={4} fill={referenceColor} stroke={surface.card} strokeWidth={2} />
                <circle cx={x(hoverIndex)} cy={y(hovered[pKey])} r={4.5} fill={color} stroke={surface.card} strokeWidth={2} />
              </g>
            )}

            {/* Hit layer: one full-height band per point */}
            {data.map((_, i) => (
              <rect
                key={`hit-${i}`}
                x={x(i) - plotW / (data.length - 1) / 2}
                y={pad.top}
                width={plotW / (data.length - 1)}
                height={plotH}
                fill="transparent"
                onMouseEnter={() => setHoverIndex(i)}
              />
            ))}
          </svg>
          {hovered && hoverIndex !== null && (
            <Tooltip
              x={x(hoverIndex)}
              containerWidth={width}
              title={formatDateLabel(hovered.label)}
              rows={[
                { swatch: fillSwatch(color), label: pName, value: fmt(hovered[pKey]) },
                { swatch: fillSwatch(referenceColor), label: rName, value: fmt(hovered[rKey]) },
              ]}
            />
          )}
        </div>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------
// 2. Segmented bar: one whole split into parts (replaces the 2-slice donut)
// ---------------------------------------------------------------------------
export interface SegmentPart {
  label: string;
  value: number;
  color: string;
  /** Optional absolute amount shown in the legend / tooltip, e.g. "1,160 TEU/d". */
  detail?: string;
}

interface SegmentedBarProps {
  parts: SegmentPart[];
  /** Hero figure above the bar, e.g. "74%". */
  headline?: string;
  headlineLabel?: string;
}

export function SegmentedBar({ parts, headline, headlineLabel }: SegmentedBarProps) {
  const [hovered, setHovered] = useState<number | null>(null);
  const [surfaceRef, width] = useMeasuredWidth(320);
  const total = parts.reduce((s, p) => s + Math.max(0, p.value), 0);

  const layout = useMemo(() => {
    const gap = 2;
    const visible = parts.map((p, i) => ({ ...p, i })).filter((p) => p.value > 0);
    const usable = Math.max(0, width - gap * Math.max(0, visible.length - 1));
    let cursor = 0;
    return visible.map((p) => {
      const share = total > 0 ? p.value / total : 0;
      const w = usable * share;
      const item = { ...p, share, x: cursor, w };
      cursor += w + gap;
      return item;
    });
  }, [parts, total, width]);

  if (total <= 0) {
    return <EmptyChart height={56} message="No allocation to show yet." />;
  }

  const pct = (share: number) => `${Math.round(share * 100)}%`;
  const fits = (w: number, text: string) => w >= text.length * 7.2 + 16;

  return (
    <div className="w-full select-none">
      {headline && (
        <div className="mb-3 flex items-baseline gap-2">
          <span className="text-[28px] font-semibold leading-none tracking-tight text-ink-primary">{headline}</span>
          {headlineLabel && <span className="text-[13px] text-ink-muted">{headlineLabel}</span>}
        </div>
      )}
      <div
        ref={surfaceRef}
        className="relative h-7 w-full"
        role="img"
        aria-label={parts.map((p) => `${p.label} ${pct(total ? p.value / total : 0)}`).join(", ")}
      >
        {layout.map((p) => {
          const label = pct(p.share);
          const textColor = "#FFFFFF";
          return (
            <div
              key={p.label}
              className="absolute top-0 flex h-7 items-center rounded-[4px] px-2 transition-opacity duration-150"
              style={{
                left: p.x,
                width: Math.max(1, p.w),
                backgroundColor: p.color,
                opacity: hovered === null || hovered === p.i ? 1 : 0.45,
              }}
              onMouseEnter={() => setHovered(p.i)}
              onMouseLeave={() => setHovered(null)}
              title={`${p.label}: ${label}${p.detail ? ` · ${p.detail}` : ""}`}
            >
              {fits(p.w, label) && (
                <span className="text-[12px] font-semibold" style={{ color: textColor }}>
                  {label}
                </span>
              )}
            </div>
          );
        })}
      </div>
      <ul className="mt-3 space-y-1.5">
        {parts.map((p, i) => {
          const share = total > 0 ? p.value / total : 0;
          const shown = layout.find((l) => l.i === i);
          const printedInBar = shown ? fits(shown.w, pct(share)) : false;
          return (
            <li
              key={p.label}
              className={`flex items-center justify-between gap-3 rounded-md px-1.5 py-1 text-[13px] transition-colors ${
                hovered === i ? "bg-paper-hover" : ""
              }`}
              onMouseEnter={() => setHovered(i)}
              onMouseLeave={() => setHovered(null)}
            >
              <span className="inline-flex items-center gap-2 text-ink-secondary">
                {fillSwatch(p.color)}
                {p.label}
              </span>
              <span className="tabular text-ink-primary">
                {p.detail ?? ""}
                {!printedInBar && <span className="ml-2 text-ink-muted">{pct(share)}</span>}
              </span>
            </li>
          );
        })}
      </ul>
    </div>
  );
}

// ---------------------------------------------------------------------------
// 3. Forecast with a 90% split-conformal band
// ---------------------------------------------------------------------------
export interface ConformalPointInput {
  date: string;
  predicted_calls: number;
  lower_90: number;
  upper_90: number;
}

interface ConformalForecastChartProps {
  observed: { date: string; calls: number }[];
  forecast: ConformalPointInput[];
  height?: number;
  unit?: string;
}

export function ConformalForecastChart({
  observed,
  forecast,
  height = 240,
  unit = "calls/d",
}: ConformalForecastChartProps) {
  const [hoverIdx, setHoverIdx] = useState<number | null>(null);
  const [showTable, setShowTable] = useState(false);
  const [surfaceRef, width] = useMeasuredWidth(640);
  const color = series[0];

  const points = [
    ...observed.map((o) => ({ date: o.date, kind: "observed" as const, value: o.calls, lower: o.calls, upper: o.calls })),
    ...forecast.map((f) => ({
      date: f.date,
      kind: "forecast" as const,
      value: f.predicted_calls,
      lower: f.lower_90,
      upper: f.upper_90,
    })),
  ];

  if (points.length < 2) {
    return <EmptyChart height={height} message="Not enough history to draw a forecast." />;
  }

  const ticks = niceTicks(0, Math.max(1, ...points.map((p) => Math.max(p.upper, p.value))), 4);
  const yMax = ticks[ticks.length - 1];
  const pad = { top: 22, right: 20, bottom: 28, left: 40 };
  const plotW = Math.max(100, width - pad.left - pad.right);
  const plotH = Math.max(60, height - pad.top - pad.bottom);
  const x = (i: number) => pad.left + (i / Math.max(1, points.length - 1)) * plotW;
  const y = (v: number) => pad.top + plotH - (Math.max(0, v) / yMax) * plotH;

  const obsN = observed.length;
  const anchor = obsN > 0 ? obsN - 1 : 0;
  const fcIdx = points.map((_, i) => i).filter((i) => i >= anchor && (i >= obsN || i === anchor));
  const obsPath = observed.map((o, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(o.calls).toFixed(1)}`).join("");
  const fcPath = fcIdx.map((i, k) => `${k ? "L" : "M"}${x(i).toFixed(1)},${y(points[i].value).toFixed(1)}`).join("");
  const band =
    fcIdx.length >= 2
      ? `${fcIdx.map((i, k) => `${k ? "L" : "M"}${x(i).toFixed(1)},${y(points[i].upper).toFixed(1)}`).join("")}` +
        `${[...fcIdx].reverse().map((i) => `L${x(i).toFixed(1)},${y(points[i].lower).toFixed(1)}`).join("")}Z`
      : "";
  const xLabels = labelIndices(points.length, Math.max(3, Math.floor(plotW / 90)));
  const fmt = (v: number) => `${v.toFixed(v >= 10 ? 0 : 1)} ${unit}`;
  const hovered = hoverIdx !== null ? points[hoverIdx] : null;
  const hasForecast = forecast.length > 0 && obsN > 0;

  return (
    <div className="w-full select-none">
      <ChartHeader
        legend={
          <>
            <LegendItem swatch={lineSwatch(color)} label="Observed" />
            <LegendItem swatch={lineSwatch(color, true)} label="Forecast" />
            <LegendItem swatch={fillSwatch(color, 0.18)} label="90% prediction band" />
          </>
        }
        showTable={showTable}
        onToggleTable={() => setShowTable((v) => !v)}
      />
      {showTable ? (
        <DataTable
          head={["Date", "Value", "90% band"]}
          rows={points.map((p) => [
            `${formatDateLabel(p.date.slice(5) || p.date)}${p.kind === "forecast" ? " (forecast)" : ""}`,
            fmt(p.value),
            p.kind === "forecast" ? `${p.lower.toFixed(1)} – ${p.upper.toFixed(1)}` : "—",
          ])}
        />
      ) : (
        <div ref={surfaceRef} className="relative w-full">
          <svg
            width={width}
            height={height}
            viewBox={`0 0 ${width} ${height}`}
            className="block w-full overflow-visible"
            role="img"
            aria-label={`Observed and forecast ${unit}, with a 90% prediction band`}
            onMouseLeave={() => setHoverIdx(null)}
          >
            {hasForecast && (
              <g>
                <rect x={x(anchor)} y={pad.top} width={pad.left + plotW - x(anchor)} height={plotH} fill={surface.sunk} opacity={0.6} />
                <text x={x(anchor) + 8} y={pad.top - 8} fill={ink.muted} fontSize={11} fontFamily={chart.font}>
                  Forecast
                </text>
              </g>
            )}
            {ticks.map((t) => (
              <g key={t}>
                <line x1={pad.left} x2={pad.left + plotW} y1={y(t)} y2={y(t)} stroke={t === 0 ? surface.lineStrong : chart.grid} strokeWidth={1} />
                <text x={pad.left - 8} y={y(t) + 4} textAnchor="end" fill={chart.axisText} fontSize={11} fontFamily={chart.font}>
                  {formatCompact(t)}
                </text>
              </g>
            ))}
            {hasForecast && <line x1={x(anchor)} x2={x(anchor)} y1={pad.top} y2={pad.top + plotH} stroke={surface.lineStrong} strokeWidth={1} />}

            {band && <path d={band} fill={color} fillOpacity={0.12} />}
            {obsPath && <path d={obsPath} fill="none" stroke={color} strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" />}
            {fcPath && (
              <path d={fcPath} fill="none" stroke={color} strokeWidth={2} strokeDasharray="5 4" strokeLinejoin="round" strokeLinecap="round" />
            )}
            {obsN > 0 && <circle cx={x(anchor)} cy={y(observed[obsN - 1].calls)} r={4} fill={color} stroke={surface.card} strokeWidth={2} />}

            {points.map((p, i) =>
              xLabels.has(i) ? (
                <text
                  key={`x-${i}`}
                  x={x(i)}
                  y={height - 8}
                  textAnchor={i === 0 ? "start" : i === points.length - 1 ? "end" : "middle"}
                  fill={chart.axisText}
                  fontSize={11}
                  fontFamily={chart.font}
                >
                  {formatDateLabel(p.date.slice(5) || p.date)}
                </text>
              ) : null
            )}

            {hovered && hoverIdx !== null && (
              <g pointerEvents="none">
                <line x1={x(hoverIdx)} x2={x(hoverIdx)} y1={pad.top} y2={pad.top + plotH} stroke={surface.lineStrong} strokeWidth={1} />
                <circle cx={x(hoverIdx)} cy={y(hovered.value)} r={4.5} fill={color} stroke={surface.card} strokeWidth={2} />
              </g>
            )}

            {points.map((_, i) => (
              <rect
                key={`hit-${i}`}
                x={x(i) - plotW / Math.max(1, points.length - 1) / 2}
                y={pad.top}
                width={plotW / Math.max(1, points.length - 1)}
                height={plotH}
                fill="transparent"
                onMouseEnter={() => setHoverIdx(i)}
              />
            ))}
          </svg>
          {hovered && hoverIdx !== null && (
            <Tooltip
              x={x(hoverIdx)}
              containerWidth={width}
              title={`${formatDateLabel(hovered.date.slice(5) || hovered.date)}${hovered.kind === "forecast" ? " · forecast" : ""}`}
              rows={[
                { swatch: fillSwatch(color), label: hovered.kind === "forecast" ? "Predicted" : "Observed", value: fmt(hovered.value) },
                ...(hovered.kind === "forecast"
                  ? [{ swatch: fillSwatch(color, 0.18), label: "90% band", value: `${hovered.lower.toFixed(1)} – ${hovered.upper.toFixed(1)}` }]
                  : []),
              ]}
            />
          )}
        </div>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------
// 4. Step small multiples: two measures on different scales share an x axis
//    (never a dual-axis plot). Used for controller cost vs evidence sufficiency.
// ---------------------------------------------------------------------------
export interface StepPoint {
  label: string;
  cumulativeCost: number;
  sufficiency: number | null;
}

interface StepSmallMultiplesProps {
  steps: StepPoint[];
  selectedIndex?: number | null;
  onSelect?: (index: number) => void;
}

export function StepSmallMultiples({ steps, selectedIndex = null, onSelect }: StepSmallMultiplesProps) {
  const [hoverIdx, setHoverIdx] = useState<number | null>(null);
  const [surfaceRef, width] = useMeasuredWidth(640);
  if (steps.length === 0) return <EmptyChart height={120} message="No operator steps recorded yet." />;

  const pad = { left: 64, right: 56 };
  const panelH = 72;
  const gap = 28;
  const plotW = Math.max(100, width - pad.left - pad.right);
  const x = (i: number) => pad.left + (steps.length === 1 ? plotW / 2 : (i / (steps.length - 1)) * plotW);
  const costMax = niceTicks(0, Math.max(1e-6, ...steps.map((s) => s.cumulativeCost)), 2).slice(-1)[0];
  const active = hoverIdx ?? selectedIndex;

  const panels = [
    {
      title: "Cumulative cost",
      color: series[0],
      max: costMax,
      value: (s: StepPoint) => s.cumulativeCost,
      fmt: (v: number) => `$${v.toFixed(v < 0.01 ? 4 : 3)}`,
    },
    {
      title: "Evidence sufficiency",
      color: series[2],
      max: 1,
      value: (s: StepPoint) => s.sufficiency,
      fmt: (v: number) => v.toFixed(2),
    },
  ];
  const height = panels.length * panelH + (panels.length - 1) * gap + 24;

  return (
    <div ref={surfaceRef} className="relative w-full select-none">
      <svg
        width={width}
        height={height}
        viewBox={`0 0 ${width} ${height}`}
        className="block w-full overflow-visible"
        role="img"
        aria-label="Cumulative controller cost and evidence sufficiency by operator step"
        onMouseLeave={() => setHoverIdx(null)}
      >
        {panels.map((panel, pi) => {
          const top = pi * (panelH + gap);
          const y = (v: number) => top + panelH - (v / panel.max) * panelH;
          const pts = steps
            .map((s, i) => ({ i, v: panel.value(s) }))
            .filter((p): p is { i: number; v: number } => p.v !== null && Number.isFinite(p.v));
          const path = pts.map((p, k) => `${k ? "L" : "M"}${x(p.i).toFixed(1)},${y(p.v).toFixed(1)}`).join("");
          const last = pts[pts.length - 1];
          return (
            <g key={panel.title}>
              <text x={0} y={top + 12} fill={ink.secondary} fontSize={12} fontWeight={500} fontFamily={chart.font}>
                {panel.title}
              </text>
              <line x1={pad.left} x2={pad.left + plotW} y1={top} y2={top} stroke={chart.grid} />
              <line x1={pad.left} x2={pad.left + plotW} y1={top + panelH} y2={top + panelH} stroke={surface.lineStrong} />
              <text x={pad.left - 8} y={top + 4} textAnchor="end" fill={chart.axisText} fontSize={10} fontFamily={chart.font}>
                {panel.fmt(panel.max)}
              </text>
              <text x={pad.left - 8} y={top + panelH + 4} textAnchor="end" fill={chart.axisText} fontSize={10} fontFamily={chart.font}>
                0
              </text>
              {path && <path d={path} fill="none" stroke={panel.color} strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" />}
              {pts.map((p) => (
                <circle
                  key={p.i}
                  cx={x(p.i)}
                  cy={y(p.v)}
                  r={active === p.i ? 5 : 4}
                  fill={panel.color}
                  stroke={surface.card}
                  strokeWidth={2}
                />
              ))}
              {last && (
                <text x={pad.left + plotW + 10} y={y(last.v) + 4} fill={ink.primary} fontSize={12} fontWeight={600} fontFamily={chart.font}>
                  {panel.fmt(last.v)}
                </text>
              )}
              {active !== null && panel.value(steps[active]) !== null && (
                <text
                  x={x(active)}
                  y={y(panel.value(steps[active]) as number) - 10}
                  textAnchor="middle"
                  fill={ink.primary}
                  fontSize={11}
                  fontWeight={600}
                  fontFamily={chart.font}
                >
                  {panel.fmt(panel.value(steps[active]) as number)}
                </text>
              )}
            </g>
          );
        })}
        {steps.map((s, i) => (
          <text
            key={`x-${i}`}
            x={x(i)}
            y={height - 4}
            textAnchor="middle"
            fill={active === i ? ink.primary : chart.axisText}
            fontSize={10.5}
            fontWeight={active === i ? 600 : 400}
            fontFamily={chart.mono}
          >
            {s.label}
          </text>
        ))}
        {active !== null && (
          <line x1={x(active)} x2={x(active)} y1={0} y2={height - 18} stroke={surface.lineStrong} pointerEvents="none" />
        )}
        {steps.map((_, i) => {
          const band = steps.length === 1 ? plotW : plotW / (steps.length - 1);
          return (
            <rect
              key={`hit-${i}`}
              x={x(i) - band / 2}
              y={0}
              width={band}
              height={height}
              fill="transparent"
              className={onSelect ? "cursor-pointer" : undefined}
              onMouseEnter={() => setHoverIdx(i)}
              onClick={() => onSelect?.(i)}
            />
          );
        })}
      </svg>
    </div>
  );
}
