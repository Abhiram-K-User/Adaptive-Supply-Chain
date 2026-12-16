import { ArrowDownRight, ArrowUpRight, Minus } from "lucide-react";
import { reference, status as statusColor } from "../../theme";

export type KpiStatus = "healthy" | "warning" | "critical" | "info" | "neutral";

export interface KpiCardProps {
  title: string;
  value: string | number;
  unit?: string;
  comparison?: string;
  trend?: "up" | "down" | "neutral";
  status?: KpiStatus;
  trendTone?: "positive" | "negative" | "neutral" | "cyan" | "purple" | "coral" | "amber" | "teal";
  subtitle?: string;
  sparklineData?: number[];
  variant?: "default" | "capsule" | "featured" | "accent" | "bordered";
  capsuleColor?: "cyan" | "purple" | "coral" | "amber";
  accent?: "cyan" | "purple" | "coral" | "amber";
}

const TONE: Record<KpiStatus, { dot: string; text: string; stroke: string }> = {
  healthy: { dot: "bg-moss", text: "text-moss", stroke: statusColor.good },
  warning: { dot: "bg-ochre", text: "text-ochre", stroke: statusColor.warning },
  critical: { dot: "bg-brick", text: "text-brick", stroke: statusColor.critical },
  info: { dot: "bg-olive-600", text: "text-olive-700", stroke: reference },
  neutral: { dot: "bg-ink-muted", text: "text-ink-secondary", stroke: reference },
};

export function KpiCard({
  title,
  value,
  unit,
  comparison,
  trend = "neutral",
  status,
  trendTone,
  subtitle,
  sparklineData,
}: KpiCardProps) {
  const resolved: KpiStatus =
    status ??
    (trendTone === "positive" || trendTone === "teal" || trendTone === "cyan"
      ? "healthy"
      : trendTone === "negative" || trendTone === "coral"
      ? "critical"
      : trendTone === "amber"
      ? "warning"
      : trendTone === "purple"
      ? "info"
      : trend === "up"
      ? "healthy"
      : trend === "down"
      ? "critical"
      : "neutral");
  const tone = TONE[resolved];

  const data = sparklineData && sparklineData.length > 1 ? sparklineData : null;
  const width = 72;
  const height = 24;
  let points = "";
  if (data) {
    const min = Math.min(...data);
    const range = Math.max(...data) - min || 1;
    points = data
      .map((v, i) => `${((i / (data.length - 1)) * width).toFixed(1)},${(height - ((v - min) / range) * (height - 4) - 2).toFixed(1)}`)
      .join(" ");
  }

  const TrendIcon = trend === "up" ? ArrowUpRight : trend === "down" ? ArrowDownRight : Minus;

  return (
    <div className="card card-hover flex min-h-[136px] flex-col justify-between p-5">
      <div className="flex items-start justify-between gap-2">
        <span className="eyebrow truncate">{title}</span>
        <span className={`mt-0.5 h-2 w-2 shrink-0 rounded-full ${tone.dot}`} title={resolved} aria-label={`Status: ${resolved}`} />
      </div>

      <div className="my-2 flex items-baseline gap-1.5">
        <span className="text-[32px] font-semibold leading-none tracking-tight text-ink-primary">{value}</span>
        {unit && <span className="font-mono text-[11px] text-ink-muted">{unit}</span>}
      </div>

      <div className="flex items-end justify-between gap-3 border-t border-paper-line pt-2">
        <div className="min-w-0 text-[12px] leading-snug">
          {comparison && <div className={`truncate font-medium ${tone.text}`}>{comparison}</div>}
          <div className="flex items-center gap-1 truncate text-ink-muted">
            <TrendIcon className="h-3 w-3 shrink-0" />
            <span className="truncate">{subtitle ?? "baseline"}</span>
          </div>
        </div>
        {data && (
          <svg width={width} height={height} className="shrink-0" aria-hidden="true">
            <polyline
              fill="none"
              stroke={reference}
              strokeWidth="1.5"
              strokeLinecap="round"
              strokeLinejoin="round"
              points={points}
            />
          </svg>
        )}
      </div>
    </div>
  );
}

export default KpiCard;
