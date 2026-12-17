import type { CanonicalEntity, DataSourcesResponse, PlanResponse } from "../types/asci";

export function escapeCsvCell(value: unknown): string {
  const str = value === null || value === undefined ? "" : String(value);
  if (/[",\r\n]/.test(str)) {
    return `"${str.replace(/"/g, '""')}"`;
  }
  return str;
}

export function buildEnrichedPlanCsv(
  planResponse: PlanResponse,
  entities: CanonicalEntity[],
  dataSources: DataSourcesResponse | null = null
): string {
  const plan = planResponse.plan;
  if (!plan?.allocations) return "";

  const entityMap = new Map(entities.map((e) => [e.id, e.name]));
  const fxRate =
    dataSources?.live_telemetry?.live_usd_inr ?? dataSources?.fx?.usd_inr ?? 84.5;
  const verdict = planResponse.verification?.overall_verdict ?? "N/A";
  const supportRate =
    planResponse.dashboard?.executive_briefing?.claim_support_rate !== undefined
      ? `${Math.round(planResponse.dashboard.executive_briefing.claim_support_rate * 100)}%`
      : "N/A";

  const headers = [
    "plan_id",
    "event_id",
    "solver_engine",
    "risk_mode",
    "verification_verdict",
    "nli_support_pct",
    "origin_id",
    "origin_name",
    "destination_id",
    "destination_name",
    "route_path",
    "commodity",
    "mode",
    "flow_teu",
    "unit_cost_usd",
    "total_cost_usd",
    "total_cost_inr",
  ];

  const rows = plan.allocations.map((a) => {
    const routePath = a.path.map((id) => entityMap.get(id) ?? id).join(" -> ");
    const totalInr = (a.total_cost * fxRate).toFixed(2);
    return [
      plan.plan_id,
      planResponse.event_id,
      plan.solver_engine,
      plan.risk_mode,
      verdict,
      supportRate,
      a.origin_id,
      entityMap.get(a.origin_id) ?? a.origin_id,
      a.destination_id,
      entityMap.get(a.destination_id) ?? a.destination_id,
      routePath,
      a.commodity,
      a.mode,
      a.flow_teu.toFixed(2),
      a.unit_cost.toFixed(2),
      a.total_cost.toFixed(2),
      totalInr,
    ]
      .map(escapeCsvCell)
      .join(",");
  });

  return [headers.join(","), ...rows].join("\n");
}

export function triggerBlobDownload(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}
