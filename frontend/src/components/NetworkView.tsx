import { useMemo, useState } from "react";
import {
  AlertTriangle,
  Anchor,
  ArrowRight,
  Boxes,
  Building,
  CheckCircle2,
  Filter,
  Layers,
  Loader2,
  MapPin,
  Navigation,
  Network as NetworkIcon,
  Search,
  ShieldAlert,
} from "lucide-react";
import { asciApi } from "../api/client";
import { CorridorMap } from "./CorridorMap";
import { KpiCard } from "./common/KpiCard";
import type {
  CanonicalEntity,
  DisruptionEvent,
  NetworkEdgeSummary,
  NetworkVulnerabilityResponse,
  PlanResponse,
  VulnerabilityNodeRow,
} from "../types/asci";

interface NetworkViewProps {
  entities: CanonicalEntity[];
  baseEdges: NetworkEdgeSummary[];
  planResponse: PlanResponse | null;
  events?: DisruptionEvent[];
  activeEvent?: DisruptionEvent | null;
  onSelectEntity?: (entity: CanonicalEntity) => void;
  onSelectNode?: (nodeId: string) => void;
}

export function NetworkView({
  entities,
  baseEdges,
  planResponse,
  events = [],
  activeEvent = null,
  onSelectEntity,
  onSelectNode,
}: NetworkViewProps) {
  const [searchQuery, setSearchQuery] = useState("");
  const [selectedType, setSelectedType] = useState<string>("ALL");
  const [selectedRegion, setSelectedRegion] = useState<string>("ALL");
  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(null);
  const [showSpofHeatmap, setShowSpofHeatmap] = useState(false);
  const [spofLoading, setSpofLoading] = useState(false);
  const [spofError, setSpofError] = useState<string | null>(null);
  const [vulnerability, setVulnerability] = useState<NetworkVulnerabilityResponse | null>(null);

  const vulnerabilityByNode = useMemo(() => {
    const map: Record<string, VulnerabilityNodeRow> = {};
    for (const row of vulnerability?.nodes ?? []) {
      map[row.entity_id] = row;
    }
    return map;
  }, [vulnerability]);

  const handleToggleSpof = async () => {
    const next = !showSpofHeatmap;
    setShowSpofHeatmap(next);
    if (next && !vulnerability) {
      setSpofLoading(true);
      setSpofError(null);
      try {
        const res = await asciApi.getNetworkVulnerability({ shock_severity: 0.85, duration_days: 4.0 });
        setVulnerability(res);
      } catch (err) {
        setSpofError(err instanceof Error ? err.message : "Failed to run N-1 vulnerability sweep");
      } finally {
        setSpofLoading(false);
      }
    }
  };

  const dash = planResponse?.dashboard ?? null;
  const planNodes = dash?.geospatial_network?.nodes ?? [];
  const planEdges = dash?.geospatial_network?.edges ?? [];

  const entityCounts = useMemo(() => {
    const counts: Record<string, number> = { ALL: entities.length };
    for (const ent of entities) {
      counts[ent.entity_type] = (counts[ent.entity_type] || 0) + 1;
    }
    return counts;
  }, [entities]);

  const regions = useMemo(() => {
    const set = new Set<string>();
    for (const ent of entities) {
      if (ent.region) set.add(ent.region);
    }
    return ["ALL", ...Array.from(set).sort()];
  }, [entities]);

  const filteredEntities = useMemo(() => {
    return entities.filter((ent) => {
      if (selectedType !== "ALL" && ent.entity_type !== selectedType)
        return false;
      if (selectedRegion !== "ALL" && ent.region !== selectedRegion)
        return false;
      if (searchQuery.trim()) {
        const q = searchQuery.toLowerCase();
        return (
          ent.name.toLowerCase().includes(q) ||
          ent.id.toLowerCase().includes(q) ||
          ent.region.toLowerCase().includes(q)
        );
      }
      return true;
    });
  }, [entities, selectedType, selectedRegion, searchQuery]);

  const selectedEntity = useMemo(
    () => entities.find((e) => e.id === selectedNodeId) ?? null,
    [entities, selectedNodeId]
  );

  const connectedEdges = useMemo(() => {
    if (!selectedNodeId) return [];
    return baseEdges.filter(
      (e) => e.source === selectedNodeId || e.target === selectedNodeId
    );
  }, [baseEdges, selectedNodeId]);

  const ports = entities.filter((e) => e.entity_type === "PORT");
  const gatewayTeu = ports.reduce((s, e) => s + (e.daily_capacity_teu ?? e.capacity_teu_per_day ?? 0), 0);
  const portStates = new Set(ports.map((e) => e.region).filter(Boolean)).size;
  const plantDemandTeu = entities
    .filter((e) => e.entity_type === "PLANT")
    .reduce((s, e) => s + (e.daily_demand_teu ?? 0), 0);
  const roadCount = baseEdges.filter((e) => e.mode === "ROAD").length;
  const railCount = baseEdges.filter(
    (e) => e.mode.includes("RAIL") || e.mode.includes("INTERMODAL")
  ).length;

  return (
    <div className="space-y-4">
      {/* Network Header Neutral KPI Cards */}
      <div className="grid grid-cols-2 gap-3.5 sm:grid-cols-4">
        <KpiCard
          title="Topology Scale"
          value={`${entities.length} Nodes`}
          comparison={`${entityCounts["PORT"] || 0} Ports`}
          status="info"
          trend="up"
          subtitle={`${entityCounts["PLANT"] || 0} Plants • ${entityCounts["ICD"] || 0} ICDs`}
        />

        <KpiCard
          title="Calibrated Transit Links"
          value={`${baseEdges.length} Links`}
          comparison={`${railCount} Rail Corridors`}
          status="healthy"
          trend="up"
          subtitle={`${roadCount} Road corridors & expressways`}
        />

        <KpiCard
          title="Gateway Throughput"
          value={Math.round(gatewayTeu).toLocaleString()}
          unit="TEU/d"
          comparison={`${entityCounts["PORT"] || 0} container ports`}
          status="healthy"
          trend="neutral"
          subtitle={`Published FY2025-26 TEU / 365 · ${portStates} states`}
        />

        <KpiCard
          title="Plant Inbound Demand"
          value={Math.round(plantDemandTeu).toLocaleString()}
          unit="TEU/d"
          comparison={`${entityCounts["PLANT"] || 0} assembly plants`}
          status="info"
          trend="neutral"
          subtitle="Cited capacity × TEU-per-vehicle parameter"
        />
      </div>

      {/* Main Interactive Map Section */}
      <div className="overflow-hidden rounded-md border border-light-border bg-white shadow-sm dark:border-dark-border dark:bg-dark-card dark:shadow-dark-card">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-light-border px-4 py-3 bg-light-elevated dark:border-dark-border dark:bg-dark-surface">
          <div className="flex items-center gap-2">
            <div className="flex h-7 w-7 items-center justify-center rounded-lg bg-teal-50 text-teal-700 dark:bg-accent-cyan/15 dark:text-accent-cyan">
              <NetworkIcon className="h-4 w-4" />
            </div>
            <div>
              <h2 className="text-xs font-bold uppercase tracking-wider text-light-text-primary dark:text-dark-text-primary">
                Live Multimodal Corridor Visualization
              </h2>
              <p className="text-[11px] text-light-text-muted dark:text-dark-text-muted">
                Interactive Cytoscape.js &amp; Leaflet GIS with OSMnx calibrated transit links
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => void handleToggleSpof()}
              disabled={spofLoading}
              className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-[11px] font-semibold transition-colors ${
                showSpofHeatmap
                  ? "border-red-300 bg-red-600 text-white"
                  : "border-amber-200 bg-amber-50 text-amber-800 hover:bg-amber-100"
              }`}
            >
              {spofLoading ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <ShieldAlert className="h-3.5 w-3.5" />
              )}
              {spofLoading
                ? "Sweeping 31 Facilities…"
                : showSpofHeatmap
                ? "Pre-Mortem SPOF Overlay: ON"
                : "Run N-1 Pre-Mortem SPOF Heatmap"}
            </button>
            <span className="chip border-olive-200 bg-olive-50 text-olive-700">
              <span className="h-1.5 w-1.5 rounded-full bg-olive-500" />
              OSMnx Calibrated
            </span>
          </div>
        </div>

        {/* Map Container */}
        <div>
          <CorridorMap
            embedded
            entities={entities}
            baseEdges={baseEdges}
            planNodes={planNodes}
            planEdges={planEdges}
            events={events}
            activeEvent={activeEvent}
            activeScenarioSummary={dash?.event_summary ?? null}
            vulnerabilityByNode={vulnerabilityByNode}
            showSpofHeatmap={showSpofHeatmap}
            onSelectNode={(id) => {
              setSelectedNodeId(id);
              onSelectNode?.(id);
            }}
          />
        </div>
      </div>

      {/* N-1 Pre-Mortem Vulnerability & SPOF Panel */}
      {showSpofHeatmap && (
        <div className="card p-4 space-y-3 border-amber-200/80">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-paper-line pb-3">
            <div className="flex items-center gap-2">
              <AlertTriangle className="h-4 w-4 text-red-600" />
              <div>
                <h3 className="text-xs font-bold uppercase tracking-wider text-ink-primary">
                  N-1 Pre-Mortem Single-Point-of-Failure (SPOF) Analysis
                </h3>
                <p className="text-[11px] text-ink-secondary">
                  Proactively simulates an 85% / 4-day outage at each Port &amp; ICD via OR-Tools GLOP to expose hidden structural bottlenecks before disasters strike.
                </p>
              </div>
            </div>
            {vulnerability && (
              <div className="flex flex-wrap items-center gap-2 font-mono text-[11px]">
                <span className="rounded-full bg-emerald-50 border border-emerald-200 px-2.5 py-0.5 text-emerald-800 font-semibold">
                  Resilience Index: {vulnerability.network_resilience_index}/100
                </span>
                <span className="rounded-full bg-red-50 border border-red-200 px-2.5 py-0.5 text-red-700 font-semibold">
                  {vulnerability.critical_spof_count} Critical · {vulnerability.high_risk_count} High
                </span>
                <span className="text-ink-muted">{vulnerability.compute_ms} ms</span>
              </div>
            )}
          </div>

          {spofError && (
            <div className="rounded-lg border border-red-200 bg-red-50 p-2.5 text-xs text-red-700">
              {spofError}
            </div>
          )}

          {vulnerability && (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-paper-line text-[10px] uppercase tracking-wider text-ink-muted">
                  <tr>
                    <th className="px-3 py-2">Rank / Facility</th>
                    <th className="px-3 py-2">Tier</th>
                    <th className="px-3 py-2">Criticality</th>
                    <th className="px-3 py-2">Baseline Load</th>
                    <th className="px-3 py-2">N-1 Cost Surge</th>
                    <th className="px-3 py-2">Unmet TEU</th>
                    <th className="px-3 py-2">Most Exposed Plant</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-paper-line/70">
                  {vulnerability.nodes.slice(0, 10).map((row, idx) => {
                    const tierCls =
                      row.spof_tier === "CRITICAL"
                        ? "bg-red-100 text-red-800"
                        : row.spof_tier === "HIGH"
                        ? "bg-amber-100 text-amber-800"
                        : row.spof_tier === "MODERATE"
                        ? "bg-sky-100 text-sky-800"
                        : "bg-emerald-100 text-emerald-800";
                    return (
                      <tr
                        key={row.entity_id}
                        onClick={() => {
                          setSelectedNodeId(row.entity_id);
                          onSelectNode?.(row.entity_id);
                        }}
                        className="cursor-pointer hover:bg-paper-hover transition-colors"
                      >
                        <td className="px-3 py-2">
                          <div className="font-semibold text-ink-primary">
                            #{idx + 1} {row.name}
                          </div>
                          <div className="font-mono text-[10px] text-ink-muted">
                            {row.entity_id} · {row.entity_type} · {row.region}
                          </div>
                        </td>
                        <td className="px-3 py-2">
                          <span className={`rounded-full px-2 py-0.5 font-mono text-[10px] font-bold ${tierCls}`}>
                            {row.spof_tier}
                          </span>
                        </td>
                        <td className="px-3 py-2 font-mono font-bold text-ink-primary">
                          {row.criticality_score}/100
                        </td>
                        <td className="px-3 py-2 font-mono text-ink-secondary">
                          {row.baseline_flow_teu.toLocaleString()} TEU/d
                        </td>
                        <td className="px-3 py-2 font-mono font-semibold text-red-700">
                          +${row.cost_surge_usd.toLocaleString()}/d
                          <span className="ml-1 text-[10px] text-ink-muted">
                            (+{row.cost_surge_pct}%)
                          </span>
                        </td>
                        <td className="px-3 py-2 font-mono">
                          {row.unmet_teu_exposure > 0 ? (
                            <span className="font-bold text-red-700">
                              {row.unmet_teu_exposure.toFixed(1)} TEU
                            </span>
                          ) : (
                            <span className="text-emerald-700">0.0 TEU</span>
                          )}
                        </td>
                        <td className="px-3 py-2 text-ink-secondary">
                          {row.most_exposed_plant_name ?? "—"}
                          {row.min_ttls_days !== null && (
                            <span className="ml-1.5 font-mono text-[10px] text-ink-muted">
                              (TTLS {row.min_ttls_days}d)
                            </span>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}

      {/* Facility Directory & Node Connectivity Details */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        {/* Left: Filterable Node Directory */}
        <div className="lg:col-span-2 overflow-hidden rounded-md border border-light-border bg-white shadow-sm dark:border-dark-border dark:bg-dark-card dark:shadow-dark-card">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-light-border p-3.5 bg-light-elevated dark:border-dark-border dark:bg-dark-surface">
            <div>
              <h3 className="text-xs font-bold uppercase tracking-wider text-light-text-primary dark:text-dark-text-primary">
                Corridor Facilities Directory ({filteredEntities.length})
              </h3>
              <p className="text-[11px] text-light-text-muted dark:text-dark-text-muted">
                Select any facility to inspect connectivity and throughput
              </p>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <div className="relative">
                <Search className="absolute left-2.5 top-2.5 h-3.5 w-3.5 text-light-text-muted dark:text-dark-text-muted" />
                <input
                  type="text"
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                  placeholder="Filter facility name..."
                  className="h-8 rounded-xl border border-light-border bg-white pl-8 pr-2.5 text-xs text-light-text-primary placeholder-light-text-muted focus:border-teal-500 focus:outline-none dark:border-dark-border dark:bg-dark-surface dark:text-dark-text-primary"
                />
              </div>

              <select
                value={selectedType}
                onChange={(e) => setSelectedType(e.target.value)}
                className="h-8 rounded-xl border border-light-border bg-white px-2.5 text-xs text-light-text-primary focus:outline-none dark:border-dark-border dark:bg-dark-surface dark:text-dark-text-primary"
              >
                <option value="ALL">All Types ({entities.length})</option>
                <option value="PORT">Ports ({entityCounts["PORT"] || 0})</option>
                <option value="PLANT">Plants ({entityCounts["PLANT"] || 0})</option>
                <option value="ICD">ICDs ({entityCounts["ICD"] || 0})</option>
                <option value="CFS">CFSs ({entityCounts["CFS"] || 0})</option>
                <option value="CORRIDOR_JUNCTION">Junctions ({entityCounts["CORRIDOR_JUNCTION"] || 0})</option>
              </select>

              <select
                value={selectedRegion}
                onChange={(e) => setSelectedRegion(e.target.value)}
                className="h-8 rounded-xl border border-light-border bg-white px-2.5 text-xs text-light-text-primary focus:outline-none dark:border-dark-border dark:bg-dark-surface dark:text-dark-text-primary"
              >
                {regions.map((reg) => (
                  <option key={reg} value={reg}>
                    {reg === "ALL" ? "All Regions" : reg}
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div className="max-h-[380px] overflow-y-auto divide-y divide-light-border dark:divide-dark-border">
            {filteredEntities.map((ent) => {
              const isSelected = selectedNodeId === ent.id;
              return (
                <div
                  key={ent.id}
                  onClick={() => {
                    setSelectedNodeId(ent.id);
                    if (onSelectEntity) onSelectEntity(ent);
                  }}
                  className={`flex items-center justify-between p-3 cursor-pointer transition ${
                    isSelected
                      ? "bg-teal-50/70 border-l-4 border-l-teal-600 dark:bg-accent-cyan/15 dark:border-l-accent-cyan"
                      : "hover:bg-light-elevated dark:hover:bg-dark-elevated"
                  }`}
                >
                  <div className="flex items-center gap-3 min-w-0 pr-2">
                    <div
                      className={`flex h-8 w-8 shrink-0 items-center justify-center rounded-xl text-xs font-bold ${
                        ent.entity_type === "PORT"
                          ? "bg-sky-100 text-sky-800 dark:bg-accent-blue/20 dark:text-accent-blue"
                          : ent.entity_type === "PLANT"
                          ? "bg-purple-100 text-purple-800 dark:bg-accent-purple/20 dark:text-accent-purpleGlow"
                          : ent.entity_type === "ICD"
                          ? "bg-amber-100 text-amber-800 dark:bg-accent-amber/20 dark:text-accent-amber"
                          : "bg-slate-100 text-slate-800 dark:bg-dark-elevated dark:text-dark-text-secondary"
                      }`}
                    >
                      {ent.entity_type === "PORT" && <Anchor className="h-4 w-4" />}
                      {ent.entity_type === "PLANT" && <Building className="h-4 w-4" />}
                      {ent.entity_type === "ICD" && <Boxes className="h-4 w-4" />}
                      {ent.entity_type !== "PORT" &&
                        ent.entity_type !== "PLANT" &&
                        ent.entity_type !== "ICD" && (
                          <MapPin className="h-4 w-4" />
                        )}
                    </div>

                    <div className="min-w-0 truncate">
                      <div className="font-semibold text-xs text-light-text-primary dark:text-dark-text-primary truncate">
                        {ent.name}
                      </div>
                      <div className="flex items-center gap-2 text-[10px] text-light-text-muted dark:text-dark-text-muted font-mono truncate">
                        <span>{ent.id}</span>
                        <span>•</span>
                        <span>{ent.region}</span>
                        {ent.daily_capacity_teu && (
                          <>
                            <span>•</span>
                            <span className="text-emerald-700 dark:text-accent-cyan font-medium">
                              Cap: {ent.daily_capacity_teu.toLocaleString()} TEU/d
                            </span>
                          </>
                        )}
                        {ent.daily_demand_teu && (
                          <>
                            <span>•</span>
                            <span className="text-purple-700 dark:text-accent-purpleGlow font-medium">
                              Dem: {ent.daily_demand_teu.toLocaleString()} TEU/d
                            </span>
                          </>
                        )}
                      </div>
                    </div>
                  </div>

                  <span className="shrink-0 text-xs font-medium text-teal-600 dark:text-accent-cyan">
                    Inspect &rarr;
                  </span>
                </div>
              );
            })}
          </div>
        </div>

        {/* Right: Selected Node Inspection Panel */}
        <div className="rounded-md border border-light-border bg-white p-4 shadow-sm dark:border-dark-border dark:bg-dark-card dark:shadow-dark-card">
          <div className="flex items-center justify-between border-b border-light-border pb-3 dark:border-dark-border">
            <h3 className="text-xs font-bold uppercase tracking-wider text-light-text-primary dark:text-dark-text-primary">
              Facility Connectivity
            </h3>
            {selectedEntity && (
              <span className="rounded-md bg-teal-50 px-2 py-0.5 font-mono text-[10px] font-bold text-teal-700 dark:bg-accent-cyan/15 dark:text-accent-cyan">
                {selectedEntity.entity_type}
              </span>
            )}
          </div>

          {selectedEntity ? (
            <div className="mt-3 space-y-4">
              <div>
                <h4 className="text-sm font-bold text-light-text-primary dark:text-dark-text-primary">
                  {selectedEntity.name}
                </h4>
                <div className="font-mono text-[11px] text-light-text-muted dark:text-dark-text-muted">
                  ID: {selectedEntity.id}
                </div>
              </div>

              <div className="grid grid-cols-2 gap-2 text-xs">
                <div className="rounded-xl border border-light-border bg-light-elevated p-2 dark:border-dark-border dark:bg-dark-surface">
                  <div className="text-[10px] text-light-text-muted dark:text-dark-text-muted">State / Region</div>
                  <div className="font-semibold text-light-text-primary dark:text-dark-text-primary">
                    {selectedEntity.region}
                  </div>
                </div>
                <div className="rounded-xl border border-light-border bg-light-elevated p-2 dark:border-dark-border dark:bg-dark-surface">
                  <div className="text-[10px] text-light-text-muted dark:text-dark-text-muted">Coordinates</div>
                  <div className="font-mono text-[10px] text-light-text-primary dark:text-dark-text-primary">
                    {selectedEntity.latitude.toFixed(3)}°N, {selectedEntity.longitude.toFixed(3)}°E
                  </div>
                </div>

                {selectedEntity.days_of_cover !== undefined &&
                  selectedEntity.days_of_cover !== null && (
                    <div className="rounded-xl border border-light-border bg-light-elevated p-2 dark:border-dark-border dark:bg-dark-surface">
                      <div className="text-[10px] text-light-text-muted dark:text-dark-text-muted">
                        Days of Cover
                      </div>
                      <div className="font-mono font-bold text-light-text-primary dark:text-dark-text-primary">
                        {selectedEntity.days_of_cover.toFixed(1)} days
                      </div>
                    </div>
                  )}

                {selectedEntity.daily_demand_teu && (
                  <div className="rounded-xl border border-light-border bg-light-elevated p-2 dark:border-dark-border dark:bg-dark-surface">
                    <div className="text-[10px] text-light-text-muted dark:text-dark-text-muted">Daily Demand</div>
                    <div className="font-mono font-bold text-purple-700 dark:text-accent-purpleGlow">
                      {selectedEntity.daily_demand_teu.toLocaleString()} TEU
                    </div>
                  </div>
                )}
              </div>

              {/* Connected Links */}
              <div>
                <div className="text-[11px] font-bold uppercase tracking-wider text-light-text-muted dark:text-dark-text-muted mb-1.5">
                  Connected Links ({connectedEdges.length})
                </div>
                <div className="max-h-[160px] overflow-y-auto space-y-1.5">
                  {connectedEdges.map((edge) => {
                    const isOutbound = edge.source === selectedEntity.id;
                    const neighborId = isOutbound ? edge.target : edge.source;
                    const isRail = edge.mode.includes("RAIL");
                    return (
                      <div
                        key={edge.id}
                        className="flex items-center justify-between rounded-xl border border-light-border bg-light-elevated p-2 text-xs dark:border-dark-border dark:bg-dark-surface"
                      >
                        <div className="flex items-center gap-1.5 truncate">
                          {isOutbound ? (
                            <ArrowRight className="h-3 w-3 text-emerald-600 dark:text-accent-cyan shrink-0" />
                          ) : (
                            <ArrowRight className="h-3 w-3 text-sky-600 dark:text-accent-blue rotate-180 shrink-0" />
                          )}
                          <span className="font-mono text-[11px] text-light-text-primary dark:text-dark-text-primary truncate">
                            {neighborId}
                          </span>
                        </div>

                        <div className="flex items-center gap-2 shrink-0 font-mono text-[10px]">
                          <span
                            className={`rounded px-1.5 py-0.2 font-bold ${
                              isRail
                                ? "bg-purple-100 text-purple-800 dark:bg-accent-purple/20 dark:text-accent-purpleGlow"
                                : "bg-sky-100 text-sky-800 dark:bg-accent-blue/20 dark:text-accent-blue"
                            }`}
                          >
                            {edge.mode}
                          </span>
                          <span className="text-light-text-muted dark:text-dark-text-muted">
                            {edge.distance_km.toFixed(0)} km
                          </span>
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>
            </div>
          ) : (
            <div className="py-12 text-center text-xs text-light-text-muted dark:text-dark-text-muted">
              Select any facility from the directory to inspect transit routes, modes, and capacity.
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
