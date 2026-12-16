import { useEffect, useRef, useMemo, useState } from "react";
import { AlertTriangle, ArrowDown, ArrowRight, ArrowUpDown, CheckCircle2, CloudRain, ExternalLink, Loader2, Route, Ship, Sparkles } from "lucide-react";
import { asciApi } from "../api/client";
import type { CanonicalEntity, FeedsStatusResponse, RouteOption, RoutesResponse } from "../types/asci";

interface RoutePlannerViewProps {
  entities: CanonicalEntity[];
  feedsStatus: FeedsStatusResponse | null;
  onSyncFeeds: () => void;
  busy: boolean;
}

const STATUS_STYLE: Record<RouteOption["status"], string> = {
  CLEAR: "bg-emerald-100 text-emerald-800 border-emerald-200",
  WATCH: "bg-amber-100 text-amber-800 border-amber-200",
  DISRUPTED: "bg-orange-100 text-orange-800 border-orange-200",
  SEVERE: "bg-rose-100 text-rose-800 border-rose-200",
};

const TYPE_LABEL: Record<string, string> = { PORT: "Port", ICD: "Inland depot", PLANT: "Plant" };

const QUICK_CORRIDORS = [
  { label: "Mundra → Maruti Manesar", sourceId: "PORT_MUNDRA", destId: "PLANT_MARUTI_MANESAR" },
  { label: "JNPA Mumbai → Skoda/VW Chakan", sourceId: "PORT_JNPA", destId: "PLANT_SKODA_VW_CHAKAN" },
  { label: "Chennai Port → Hyundai Irungattukottai", sourceId: "PORT_CHENNAI", destId: "PLANT_HYUNDAI_CHENNAI" },
  { label: "Krishnapatnam → Kia Penukonda", sourceId: "PORT_KRISHNAPATNAM", destId: "PLANT_KIA_PENUKONDA" },
] as const;

function label(e: CanonicalEntity) {
  return `${e.name} (${e.region})`;
}

/** Simple route finder: source + destination -> every route, with live disruptions on each. */
export function RoutePlannerView({ entities, feedsStatus, onSyncFeeds, busy }: RoutePlannerViewProps) {
  const [source, setSource] = useState("");
  const [destination, setDestination] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<RoutesResponse | null>(null);
  const [expanded, setExpanded] = useState<number | null>(0);

  const byLabel = useMemo(() => {
    const m = new Map<string, string>();
    for (const e of entities) {
      m.set(label(e).toLowerCase(), e.id);
      m.set(e.name.toLowerCase(), e.id);
      m.set(e.id.toLowerCase(), e.id);
    }
    return m;
  }, [entities]);
  const sorted = useMemo(
    () => [...entities].sort((a, b) => a.entity_type.localeCompare(b.entity_type) || a.name.localeCompare(b.name)),
    [entities]
  );

  const resolve = (text: string) => byLabel.get(text.trim().toLowerCase()) ?? text.trim();

  // Only the latest search may write results (a quick-corridor click can overlap a typed search).
  const searchRequestRef = useRef(0);
  const runSearch = async (srcInput: string, dstInput: string) => {
    if (!srcInput.trim() || !dstInput.trim()) {
      setError("Enter both a source and a destination.");
      return;
    }
    const requestId = ++searchRequestRef.current;
    const isLatest = () => requestId === searchRequestRef.current;
    setLoading(true);
    setError(null);
    try {
      const res = await asciApi.findRoutes(resolve(srcInput), resolve(dstInput));
      if (!isLatest()) return;
      // Keep the search in the URL (?from=…&to=…) so results can be shared and survive a reload.
      const url = new URL(window.location.href);
      url.searchParams.set("from", res.source.id);
      url.searchParams.set("to", res.destination.id);
      window.history.replaceState(window.history.state, "", url);
      setResult(res);
      setExpanded(res.routes.length ? 0 : null);
    } catch (err) {
      if (!isLatest()) return;
      setResult(null);
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      if (isLatest()) setLoading(false);
    }
  };

  const search = () => {
    if (loading) return;
    return runSearch(source, destination);
  };

  const selectQuickCorridor = (sourceId: string, destId: string) => {
    const srcEnt = entities.find((e) => e.id === sourceId);
    const dstEnt = entities.find((e) => e.id === destId);
    const srcText = srcEnt ? label(srcEnt) : sourceId;
    const dstText = dstEnt ? label(dstEnt) : destId;
    setSource(srcText);
    setDestination(dstText);
    void runSearch(sourceId, destId);
  };

  // Deep link: /?tab=routes&from=PORT_CHENNAI&to=PLANT_HYUNDAI_CHENNAI runs that search once entities load.
  const deepLinkDone = useRef(false);
  useEffect(() => {
    if (deepLinkDone.current || entities.length === 0) return;
    deepLinkDone.current = true;
    const params = new URLSearchParams(window.location.search);
    const from = params.get("from");
    const to = params.get("to");
    if (from && to) selectQuickCorridor(from, to);
  }, [entities]); // eslint-disable-line react-hooks/exhaustive-deps

  const counts = useMemo(() => {
    const c = { CLEAR: 0, WATCH: 0, DISRUPTED: 0, SEVERE: 0 };
    for (const r of result?.routes ?? []) c[r.status] += 1;
    return c;
  }, [result]);

  return (
    <div className="space-y-4">
      <div className="card p-5">
        <div className="grid grid-cols-1 items-end gap-3 md:grid-cols-[1fr_auto_1fr_auto]">
          <div>
            <label className="eyebrow mb-1.5 block">Source</label>
            <input
              list="route-places"
              value={source}
              onChange={(e) => setSource(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && void search()}
              placeholder="e.g. Mundra, JNPA, Chennai Port"
              className="h-11 w-full rounded-xl border border-paper-line bg-paper-card px-3.5 text-[14px] focus:border-olive-600 focus:outline-none"
            />
          </div>
          <button
            type="button"
            title="Swap"
            onClick={() => {
              setSource(destination);
              setDestination(source);
            }}
            className="mb-1 inline-flex h-9 w-9 items-center justify-center rounded-full border border-paper-line text-ink-secondary hover:bg-paper-hover"
          >
            <ArrowUpDown className="h-4 w-4" />
          </button>
          <div>
            <label className="eyebrow mb-1.5 block">Destination</label>
            <input
              list="route-places"
              value={destination}
              onChange={(e) => setDestination(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && void search()}
              placeholder="e.g. Maruti Manesar, Hyundai Chennai"
              className="h-11 w-full rounded-xl border border-paper-line bg-paper-card px-3.5 text-[14px] focus:border-olive-600 focus:outline-none"
            />
          </div>
          <button type="button" onClick={() => void search()} disabled={loading} className="btn-lime h-11 px-5">
            {loading ? <Loader2 className="h-4 w-4 animate-spin" /> : <Route className="h-4 w-4" />}
            Find routes
          </button>
        </div>
        <datalist id="route-places">
          {sorted.map((e) => (
            <option key={e.id} value={label(e)}>
              {TYPE_LABEL[e.entity_type] ?? e.entity_type}
            </option>
          ))}
        </datalist>
        <div className="mt-3 flex flex-wrap items-center gap-1.5">
          <span className="text-[11px] font-medium uppercase tracking-wider text-ink-muted">Popular corridors:</span>
          {QUICK_CORRIDORS.map((c) => (
            <button
              key={`${c.sourceId}-${c.destId}`}
              type="button"
              disabled={loading}
              onClick={() => selectQuickCorridor(c.sourceId, c.destId)}
              className="rounded-full border border-paper-line bg-paper-bg px-3 py-1 text-[12px] text-ink-secondary transition hover:border-olive-600/50 hover:text-ink-primary disabled:opacity-50"
            >
              {c.label}
            </button>
          ))}
        </div>
        <div className="mt-3 flex flex-wrap items-center justify-between gap-2 text-[12px] text-ink-muted">
          <span>
            {entities.length} places: ports, inland container depots and plants across India. Disruptions come from the
            latest live sync.
          </span>
          <button type="button" onClick={onSyncFeeds} disabled={busy} className="underline disabled:opacity-50">
            {feedsStatus?.last_polled_at
              ? `Live feeds synced ${new Date(feedsStatus.last_polled_at).toLocaleTimeString()} · sync again`
              : "Live feeds not synced yet · sync now"}
          </button>
        </div>
      </div>

      {error && <div className="rounded-xl border border-brick/30 bg-brick-soft px-4 py-3 text-[13px]">{error}</div>}

      {result && (
        <div className="space-y-3">
          <div className="flex flex-wrap items-baseline justify-between gap-2">
            <h2 className="font-display text-[26px] leading-tight">
              {result.source.name} <ArrowRight className="inline h-5 w-5" /> {result.destination.name}
            </h2>
            <div className="text-[12.5px] text-ink-secondary">
              {result.route_count} route{result.route_count === 1 ? "" : "s"} · {counts.CLEAR} clear · {counts.WATCH} watch ·{" "}
              {counts.DISRUPTED + counts.SEVERE} disrupted
            </div>
          </div>

          {(result.endpoint_disruptions?.length ?? 0) > 0 && (
            <div className="rounded-xl border border-brick/25 bg-brick-soft/60 px-4 py-3 text-[13px] text-ink-primary">
              <div className="flex items-center gap-1.5 font-semibold">
                <AlertTriangle className="h-4 w-4 text-brick" />
                Disrupted at the source or destination: affects every route below
              </div>
              <ul className="mt-1.5 space-y-0.5 text-[12.5px] text-ink-secondary">
                {result.endpoint_disruptions!.map((d, k) => (
                  <li key={k}>
                    <b className="text-ink-primary">{d.at_name}</b> · severity {Math.round(d.severity * 100)}% · {d.title}
                  </li>
                ))}
              </ul>
            </div>
          )}

          {result.recommendation && result.routes[result.recommendation.index] && (
            <div className="flex items-start gap-2 text-[13px] text-ink-secondary">
              <Sparkles className="mt-0.5 h-4 w-4 shrink-0 text-olive-600" />
              <span>
                <b className="text-ink-primary">Recommended: route #{result.recommendation.index + 1}.</b>{" "}
                {result.recommendation.reason}
              </span>
            </div>
          )}

          {result.routes.length === 0 && (
            <div className="card p-6 text-center text-[13px] text-ink-muted">No route connects these two places on the network.</div>
          )}

          {result.routes.map((r, i) => {
            const open = expanded === i;
            return (
              <div
                key={i}
                className={`card overflow-hidden ${r.recommended ? "border-olive-500 ring-1 ring-olive-500/30" : ""}`}
              >
                <button
                  type="button"
                  onClick={() => setExpanded(open ? null : i)}
                  className="flex w-full flex-wrap items-center gap-3 px-4 py-3 text-left hover:bg-paper-hover"
                >
                  <span className="w-6 font-mono text-[12px] text-ink-muted">#{i + 1}</span>
                  {r.recommended && (
                    <span className="chip border-olive-500 bg-olive-50 text-olive-700">Recommended</span>
                  )}
                  <span className={`rounded-full border px-2.5 py-0.5 font-mono text-[10.5px] font-bold ${STATUS_STYLE[r.status]}`}>
                    {r.status}
                  </span>
                  <span className="min-w-0 flex-1 truncate text-[13.5px]">
                    {r.nodes.map((n) => n.name.replace(/ \(CONCOR\)$/, "")).join("  →  ")}
                  </span>
                  <span className="font-mono text-[12px] text-ink-secondary">
                    {r.distance_km.toLocaleString()} km · {r.transit_time_hrs.toFixed(1)} h · ${Math.round(r.cost_usd_per_teu).toLocaleString()}/TEU ·{" "}
                    {r.modes.join("+")}
                  </span>
                  {r.disruptions.length > 0 ? (
                    <span
                      className="inline-flex items-center gap-1 text-[12px] text-brick"
                      title="Combined disruption exposure on intermediate stops"
                    >
                      <AlertTriangle className="h-3.5 w-3.5" /> {r.disruptions.length}
                      {r.disruption_exposure !== undefined && (
                        <span className="font-mono text-[11px]">· {Math.round(r.disruption_exposure * 100)}%</span>
                      )}
                    </span>
                  ) : (
                    <CheckCircle2 className="h-4 w-4 text-moss" />
                  )}
                </button>

                {open && (
                  <div className="grid grid-cols-1 gap-4 border-t border-paper-line px-4 py-4 lg:grid-cols-2">
                    <div>
                      <div className="eyebrow mb-2">Legs</div>
                      <ol className="space-y-1.5 text-[12.5px]">
                        {r.legs.map((leg, j) => (
                          <li key={j} className="flex items-start gap-2">
                            <ArrowDown className="mt-0.5 h-3.5 w-3.5 shrink-0 text-ink-muted" />
                            <span className="flex-1">
                              <b>{r.nodes[j].name}</b> to <b>{r.nodes[j + 1].name}</b>
                              <span className="block font-mono text-[11px] text-ink-muted">
                                {leg.mode} · {leg.distance_km} km · {leg.transit_time_hrs} h · ${leg.cost_usd_per_teu}/TEU
                              </span>
                            </span>
                          </li>
                        ))}
                      </ol>
                    </div>
                    <div>
                      <div className="eyebrow mb-2">Disruptions at stops along the way</div>
                      {r.disruptions.length === 0 ? (
                        <p className="text-[12.5px] text-ink-muted">
                          None reported at any stop on this route in the latest live data.
                        </p>
                      ) : (
                        <ul className="space-y-2">
                          {r.disruptions.map((d, k) => (
                            <li key={k} className="rounded-lg border border-paper-line bg-paper-sunk p-2.5 text-[12.5px]">
                              <div className="flex items-center gap-1.5 font-semibold">
                                {d.kind === "WEATHER" ? (
                                  <CloudRain className="h-3.5 w-3.5" />
                                ) : d.kind === "PORT_ACTIVITY" ? (
                                  <Ship className="h-3.5 w-3.5" />
                                ) : (
                                  <AlertTriangle className="h-3.5 w-3.5 text-brick" />
                                )}
                                {d.at_name} · severity {Math.round(d.severity * 100)}%
                              </div>
                              <div className="mt-0.5">{d.title}</div>
                              <div className="mt-0.5 text-[11px] text-ink-muted">
                                {d.source}
                                {d.duration_days ? ` · expected ${d.duration_days} days` : ""}
                                {d.url && (
                                  <>
                                    {" · "}
                                    <a href={d.url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-0.5 underline">
                                      source <ExternalLink className="h-3 w-3" />
                                    </a>
                                  </>
                                )}
                              </div>
                            </li>
                          ))}
                        </ul>
                      )}
                    </div>
                  </div>
                )}
              </div>
            );
          })}
          <p className="text-[11px] text-ink-muted">{result.basis}</p>
        </div>
      )}
    </div>
  );
}

export default RoutePlannerView;
