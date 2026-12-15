import { useEffect, useState } from "react";

/** Width of the element in CSS pixels, so SVG text renders at its stated size. */
function useMeasuredWidth(fallback: number) {
  const [el, setEl] = useState<HTMLDivElement | null>(null);
  const [width, setWidth] = useState(fallback);
  useEffect(() => {
    if (!el) return;
    const update = () => setWidth(Math.max(320, Math.round(el.getBoundingClientRect().width)));
    update();
    const observer = new ResizeObserver(update);
    observer.observe(el);
    return () => observer.disconnect();
  }, [el]);
  return [setEl, width] as const;
}

// ---------------------------------------------------------------------------
// 1. Professional Business Intelligence Trend Chart (Demand vs Throughput)
// ---------------------------------------------------------------------------
export interface TrendDataPoint {
  label: string;
  seriesA: number; // e.g. Demand / Predicted Inflow
  seriesB: number; // e.g. Delivered / Historical Baseline
}

interface TrendAreaChartProps {
  data: TrendDataPoint[];
  seriesAName?: string;
  seriesBName?: string;
  height?: number;
  unit?: string;
}

export function TrendAreaChart({
  data,
  seriesAName = "Predicted Inflow",
  seriesBName = "Historical Baseline",
  height = 230,
  unit = "TEU",
}: TrendAreaChartProps) {
  const [hoverIndex, setHoverIndex] = useState<number | null>(null);
  const [surfaceRef, width] = useMeasuredWidth(640);

  if (!data || data.length === 0) {
    return (
      <div className="flex h-48 items-center justify-center text-xs text-light-text-muted dark:text-dark-text-muted">
        No analytical trend data available.
      </div>
    );
  }

  const allValues = data.flatMap((d) => [d.seriesA, d.seriesB]);
  const minVal = Math.min(...allValues) * 0.95;
  const maxVal = Math.max(...allValues) * 1.05;
  const valRange = maxVal - minVal || 1;

  const paddingLeft = 55;
  const paddingRight = 20;
  const paddingTop = 20;
  const paddingBottom = 30;
  const graphWidth = width - paddingLeft - paddingRight;
  const graphHeight = height - paddingTop - paddingBottom;

  const getX = (idx: number) =>
    paddingLeft + (idx / (data.length - 1)) * graphWidth;
  const getY = (val: number) =>
    paddingTop + graphHeight - ((val - minVal) / valRange) * graphHeight;

  const pointsA = data.map((d, i) => `${getX(i)},${getY(d.seriesA)}`).join(" ");
  const pointsB = data.map((d, i) => `${getX(i)},${getY(d.seriesB)}`).join(" ");

  const areaA = `${getX(0)},${paddingTop + graphHeight} ${pointsA} ${getX(
    data.length - 1
  )},${paddingTop + graphHeight}`;

  const hoveredPoint = hoverIndex !== null ? data[hoverIndex] : null;

  // Horizontal Gridline ticks
  const yTicks = [
    maxVal,
    minVal + valRange * 0.66,
    minVal + valRange * 0.33,
    minVal,
  ];

  return (
    <div className="relative w-full select-none">
      {/* Header Legend & Live Inspection */}
      <div className="flex items-center justify-between text-xs mb-3 border-b border-light-border/60 dark:border-dark-border/60 pb-2">
        <div className="flex items-center gap-5">
          <div className="flex items-center gap-2">
            <span className="h-2.5 w-2.5 rounded-sm bg-google-blue" />
            <span className="font-semibold text-light-text-primary dark:text-dark-text-primary">
              {seriesAName}
            </span>
          </div>
          <div className="flex items-center gap-2">
            <span className="h-2.5 w-2.5 rounded-sm bg-slate-400 dark:bg-slate-500" />
            <span className="font-semibold text-light-text-secondary dark:text-dark-text-secondary">
              {seriesBName}
            </span>
          </div>
        </div>

        {hoveredPoint ? (
          <div className="flex items-center gap-3 text-xs">
            <span className="text-light-text-muted dark:text-dark-text-muted">
              {hoveredPoint.label}:
            </span>
            <span className="font-bold text-google-blue">
              {hoveredPoint.seriesA.toFixed(0)} {unit}
            </span>
            <span className="text-light-text-muted dark:text-dark-text-muted">/</span>
            <span className="font-bold text-light-text-secondary dark:text-dark-text-secondary">
              {hoveredPoint.seriesB.toFixed(0)} {unit}
            </span>
          </div>
        ) : (
          <span className="text-[11px] text-light-text-muted dark:text-dark-text-muted">
            Hover over nodes for interval inspection
          </span>
        )}
      </div>

      {/* SVG Responsive Surface */}
      <div ref={surfaceRef} className="w-full overflow-hidden">
        <svg
          viewBox={`0 0 ${width} ${height}`}
          className="w-full h-auto overflow-visible"
          onMouseLeave={() => setHoverIndex(null)}
        >
          <defs>
            <linearGradient id="areaGradientBlue" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor="#56661A" stopOpacity="0.12" />
              <stop offset="100%" stopColor="#56661A" stopOpacity="0.0" />
            </linearGradient>
          </defs>

          {/* Horizontal Gridlines & Y-Axis Labels */}
          {yTicks.map((tick, i) => {
            const y = getY(tick);
            return (
              <g key={i}>
                <line
                  x1={paddingLeft}
                  y1={y}
                  x2={width - paddingRight}
                  y2={y}
                  stroke="currentColor"
                  className="text-light-border dark:text-dark-border"
                  strokeWidth="1"
                  strokeDasharray="2 3"
                />
                <text
                  x={paddingLeft - 8}
                  y={y + 4}
                  textAnchor="end"
                  className="fill-light-text-muted dark:fill-dark-text-muted text-[11px]"
                >
                  {tick.toFixed(0)}
                </text>
              </g>
            );
          })}

          {/* Area Fill for Series A */}
          <polygon points={areaA} fill="url(#areaGradientBlue)" />

          {/* Series B Line (Baseline) */}
          <polyline
            fill="none"
            stroke="#A8A294"
            strokeWidth="1.8"
            strokeDasharray="4 3"
            strokeLinecap="round"
            strokeLinejoin="round"
            points={pointsB}
          />

          {/* Series A Line (Google Blue) */}
          <polyline
            fill="none"
            stroke="#56661A"
            strokeWidth="2.2"
            strokeLinecap="round"
            strokeLinejoin="round"
            points={pointsA}
          />

          {/* Interactive Data Points */}
          {data.map((d, i) => {
            const cx = getX(i);
            const cyA = getY(d.seriesA);
            const cyB = getY(d.seriesB);
            const isHovered = hoverIndex === i;

            return (
              <g
                key={i}
                className="cursor-pointer"
                onMouseEnter={() => setHoverIndex(i)}
              >
                {/* Vertical hover crosshair */}
                {isHovered && (
                  <line
                    x1={cx}
                    y1={paddingTop}
                    x2={cx}
                    y2={paddingTop + graphHeight}
                    stroke="#56661A"
                    strokeWidth="1"
                    strokeDasharray="3 3"
                    className="opacity-70"
                  />
                )}

                {/* Node Markers */}
                <circle
                  cx={cx}
                  cy={cyB}
                  r={isHovered ? 4 : 2.5}
                  fill="#A8A294"
                />
                <circle
                  cx={cx}
                  cy={cyA}
                  r={isHovered ? 5 : 3.5}
                  fill="#56661A"
                  stroke="#FFFFFF"
                  strokeWidth="1.5"
                />

                {/* Invisible hover hitbox */}
                <rect
                  x={cx - graphWidth / (data.length * 2)}
                  y={paddingTop}
                  width={graphWidth / data.length}
                  height={graphHeight}
                  fill="transparent"
                />
              </g>
            );
          })}

          {/* X-Axis Labels */}
          {data.map((d, i) => (
            <text
              key={i}
              x={getX(i)}
              y={height - 8}
              textAnchor="middle"
              className="fill-light-text-muted dark:fill-dark-text-muted text-[11px]"
            >
              {d.label}
            </text>
          ))}
        </svg>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// 2. Structured Segmented Donut Chart (Mode Split & Commodity Distribution)
// ---------------------------------------------------------------------------
export interface DonutSegment {
  label: string;
  value: number;
  color: string;
}

interface DonutChartProps {
  segments: DonutSegment[];
  centerTitle?: string;
  centerSubtitle?: string;
  centerLabel?: string;
  centerValue?: string;
  size?: number;
}

export function DonutChart({
  segments,
  centerTitle,
  centerSubtitle,
  centerLabel,
  centerValue,
  size = 180,
}: DonutChartProps) {
  const [hoveredIdx, setHoveredIdx] = useState<number | null>(null);

  const displayTitle = centerValue ?? centerTitle ?? "Total";
  const displaySubtitle = centerLabel ?? centerSubtitle ?? "Throughput";

  const total = segments.reduce((sum, s) => sum + s.value, 0) || 1;

  const center = size / 2;
  const radius = size * 0.38;
  const strokeWidth = 16;
  const circumference = 2 * Math.PI * radius;

  let currentAngle = 0;
  const arcSegments = segments.map((seg, idx) => {
    const fraction = seg.value / total;
    const strokeDasharray = `${circumference * fraction} ${
      circumference * (1 - fraction)
    }`;
    const strokeDashoffset = -currentAngle * circumference;
    currentAngle += fraction;

    return {
      ...seg,
      strokeDasharray,
      strokeDashoffset,
      fraction,
      idx,
    };
  });

  return (
    <div className="flex flex-col sm:flex-row items-center gap-6 select-none">
      {/* Donut SVG Ring */}
      <div className="relative shrink-0" style={{ width: size, height: size }}>
        <svg
          width={size}
          height={size}
          viewBox={`0 0 ${size} ${size}`}
          className="transform -rotate-90"
        >
          {/* Base track ring */}
          <circle
            cx={center}
            cy={center}
            r={radius}
            fill="transparent"
            stroke="currentColor"
            className="text-light-border dark:text-dark-border"
            strokeWidth={strokeWidth}
          />

          {/* Segment Arcs */}
          {arcSegments.map((arc) => (
            <circle
              key={arc.idx}
              cx={center}
              cy={center}
              r={radius}
              fill="transparent"
              stroke={arc.color}
              strokeWidth={hoveredIdx === arc.idx ? strokeWidth + 3 : strokeWidth}
              strokeDasharray={arc.strokeDasharray}
              strokeDashoffset={arc.strokeDashoffset}
              strokeLinecap="butt"
              className="transition-all duration-150 cursor-pointer"
              onMouseEnter={() => setHoveredIdx(arc.idx)}
              onMouseLeave={() => setHoveredIdx(null)}
            />
          ))}
        </svg>

        {/* Center Label */}
        <div className="absolute inset-0 flex flex-col items-center justify-center pointer-events-none">
          <span
            className="max-w-[70%] text-center font-display leading-none text-ink-primary"
            style={{ fontSize: Math.round(size * 0.15) }}
          >
            {hoveredIdx !== null
              ? `${segments[hoveredIdx].value}%`
              : displayTitle}
          </span>
          <span className="text-[10px] text-light-text-muted dark:text-dark-text-muted uppercase tracking-wider">
            {hoveredIdx !== null
              ? segments[hoveredIdx].label
              : displaySubtitle}
          </span>
        </div>
      </div>

      {/* Legend Column */}
      <div className="flex flex-col gap-2 w-full text-xs">
        {segments.map((seg, idx) => {
          const pct = Math.round((seg.value / total) * 100);
          const isHovered = hoveredIdx === idx;
          return (
            <div
              key={idx}
              className={`flex items-center justify-between p-1.5 rounded transition-colors cursor-pointer ${
                isHovered
                  ? "bg-light-secondary dark:bg-dark-elevated"
                  : "hover:bg-light-hover dark:hover:bg-dark-hover"
              }`}
              onMouseEnter={() => setHoveredIdx(idx)}
              onMouseLeave={() => setHoveredIdx(null)}
            >
              <div className="flex items-center gap-2.5 truncate pr-2">
                <span
                  className="h-2.5 w-2.5 rounded-sm shrink-0"
                  style={{ backgroundColor: seg.color }}
                />
                <span className="text-light-text-secondary dark:text-dark-text-secondary truncate">
                  {seg.label}
                </span>
              </div>
              <span className="font-bold text-light-text-primary dark:text-dark-text-primary whitespace-nowrap">
                {seg.value}% ({pct}%)
              </span>
            </div>
          );
        })}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// 2b. Holt-Winters + 90% Split-Conformal Prediction Band Chart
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
  height = 220,
  unit = "calls/d",
}: ConformalForecastChartProps) {
  const [hoverIdx, setHoverIdx] = useState<number | null>(null);
  const [surfaceRef, width] = useMeasuredWidth(640);

  const combined = [
    ...observed.map((o) => ({
      date: o.date,
      kind: "observed" as const,
      value: o.calls,
      lower: o.calls,
      upper: o.calls,
    })),
    ...forecast.map((f) => ({
      date: f.date,
      kind: "forecast" as const,
      value: f.predicted_calls,
      lower: f.lower_90,
      upper: f.upper_90,
    })),
  ];

  if (combined.length < 2) {
    return (
      <div className="flex h-44 items-center justify-center text-[12.5px] text-ink-muted">
        Insufficient history + forecast points to render conformal band.
      </div>
    );
  }

  const pad = { top: 20, right: 20, bottom: 32, left: 46 };
  const plotW = Math.max(120, width - pad.left - pad.right);
  const plotH = Math.max(80, height - pad.top - pad.bottom);

  const rawMax = Math.max(1, ...combined.map((p) => p.upper), ...combined.map((p) => p.value));
  const rawMin = Math.max(0, Math.min(...combined.map((p) => p.lower), ...combined.map((p) => p.value)));
  const span = Math.max(1, rawMax - rawMin);
  const yMin = Math.max(0, rawMin - span * 0.12);
  const yMax = rawMax + span * 0.12;

  const getX = (idx: number) =>
    pad.left + (idx / Math.max(1, combined.length - 1)) * plotW;
  const getY = (val: number) =>
    pad.top + plotH - ((val - yMin) / Math.max(1e-6, yMax - yMin)) * plotH;

  const obsCount = observed.length;
  const obsPath = observed
    .map((o, i) => `${i === 0 ? "M" : "L"}${getX(i).toFixed(1)},${getY(o.calls).toFixed(1)}`)
    .join(" ");

  const fcStartIdx = Math.max(0, obsCount - 1);
  const fcAnchor =
    obsCount > 0 && forecast.length > 0
      ? [
          {
            date: observed[obsCount - 1].date,
            predicted_calls: observed[obsCount - 1].calls,
            lower_90: observed[obsCount - 1].calls,
            upper_90: observed[obsCount - 1].calls,
          },
          ...forecast,
        ]
      : forecast;

  const fcLinePath = fcAnchor
    .map(
      (pt, i) =>
        `${i === 0 ? "M" : "L"}${getX(fcStartIdx + i).toFixed(1)},${getY(pt.predicted_calls).toFixed(1)}`
    )
    .join(" ");

  const upperPts = fcAnchor
    .map((pt, i) => `${getX(fcStartIdx + i).toFixed(1)},${getY(pt.upper_90).toFixed(1)}`)
    .join(" ");
  const lowerPtsRev = [...fcAnchor]
    .reverse()
    .map(
      (pt, i) =>
        `${getX(fcStartIdx + (fcAnchor.length - 1 - i)).toFixed(1)},${getY(pt.lower_90).toFixed(1)}`
    )
    .join(" ");
  const bandPolygon = fcAnchor.length >= 2 ? `${upperPts} ${lowerPtsRev}` : "";

  const yTicks = [0, 0.25, 0.5, 0.75, 1].map((t) => yMin + (yMax - yMin) * t);
  const labelStep = Math.max(1, Math.ceil(combined.length / 7));

  return (
    <div ref={surfaceRef} className="relative w-full select-none">
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2 text-[11.5px]">
        <div className="flex flex-wrap items-center gap-4 text-ink-secondary">
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-full bg-[#23261d]" />
            Observed calls
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="inline-block w-4 border-t-2 border-dashed border-[#56661a]" />
            Holt-Winters forecast
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-3.5 rounded-sm border border-[#56661a]/40 bg-[#56661a]/20" />
            90% conformal band
          </span>
        </div>
        {hoverIdx !== null && combined[hoverIdx] && (
          <div className="rounded-lg border border-paper-line bg-paper-elevated px-2.5 py-0.5 font-mono text-[11px] text-ink-primary">
            {combined[hoverIdx].date}:{" "}
            <strong>{combined[hoverIdx].value.toFixed(2)}</strong> {unit}
            {combined[hoverIdx].kind === "forecast" && (
              <span className="ml-1.5 text-ink-muted">
                [{combined[hoverIdx].lower.toFixed(2)} – {combined[hoverIdx].upper.toFixed(2)}]
              </span>
            )}
          </div>
        )}
      </div>

      <svg
        width={width}
        height={height}
        viewBox={`0 0 ${width} ${height}`}
        className="w-full overflow-visible"
        onMouseLeave={() => setHoverIdx(null)}
      >
        {yTicks.map((tick, i) => {
          const y = getY(tick);
          return (
            <g key={i}>
              <line
                x1={pad.left}
                y1={y}
                x2={pad.left + plotW}
                y2={y}
                stroke="#e4dfd3"
                strokeDasharray="3 3"
              />
              <text
                x={pad.left - 8}
                y={y + 3}
                textAnchor="end"
                className="fill-[#7c796e] font-mono text-[10px]"
              >
                {tick.toFixed(tick >= 10 ? 0 : 1)}
              </text>
            </g>
          );
        })}

        {obsCount > 0 && forecast.length > 0 && (
          <line
            x1={getX(obsCount - 1)}
            y1={pad.top}
            x2={getX(obsCount - 1)}
            y2={pad.top + plotH}
            stroke="#c9c2b2"
            strokeDasharray="2 3"
          />
        )}

        {bandPolygon && (
          <polygon points={bandPolygon} fill="rgba(86, 102, 26, 0.16)" />
        )}

        {obsPath && (
          <path d={obsPath} fill="none" stroke="#23261d" strokeWidth={2.1} />
        )}

        {fcLinePath && (
          <path
            d={fcLinePath}
            fill="none"
            stroke="#56661a"
            strokeWidth={2.2}
            strokeDasharray="5 4"
          />
        )}

        {combined.map((pt, i) => (
          <g key={`${pt.date}-${i}`}>
            {(i % labelStep === 0 || i === combined.length - 1) && (
              <text
                x={getX(i)}
                y={pad.top + plotH + 18}
                textAnchor="middle"
                className="fill-[#7c796e] font-mono text-[10px]"
              >
                {pt.date.slice(5)}
              </text>
            )}
            <circle
              cx={getX(i)}
              cy={getY(pt.value)}
              r={hoverIdx === i ? 4.5 : 2.6}
              fill={pt.kind === "observed" ? "#23261d" : "#56661a"}
              stroke="#fbfaf6"
              strokeWidth={1.2}
            />
            <rect
              x={getX(i) - plotW / Math.max(2, combined.length * 2)}
              y={pad.top}
              width={plotW / Math.max(1, combined.length)}
              height={plotH}
              fill="transparent"
              className="cursor-crosshair"
              onMouseEnter={() => setHoverIdx(i)}
            />
          </g>
        ))}

        {hoverIdx !== null && combined[hoverIdx] && (
          <line
            x1={getX(hoverIdx)}
            y1={pad.top}
            x2={getX(hoverIdx)}
            y2={pad.top + plotH}
            stroke="#56661a"
            strokeWidth={1}
            strokeDasharray="3 3"
            className="pointer-events-none"
          />
        )}
      </svg>
    </div>
  );
}
