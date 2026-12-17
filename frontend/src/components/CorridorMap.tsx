import { useEffect, useMemo, useRef, useState } from "react";
import cytoscape, { type Core, type ElementDefinition } from "cytoscape";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import {
  Compass,
  Eye,
  EyeOff,
  Focus,
  Globe,
  Map as MapIcon,
  Maximize2,
  Network,
} from "lucide-react";
import type {
  CanonicalEntity,
  CytoscapeEdge,
  CytoscapeNode,
  DashboardPayload,
  DisruptionEvent,
  NetworkEdgeSummary,
  VulnerabilityNodeRow,
} from "../types/asci";
import { brand, ink, mode, reference, status } from "../theme";

/** Map roles. Node type = ink tones; status = amber / coral / green (always with the legend);
 * flows = the same road / rail identities used by every chart. */
const MAP: Record<string, string> = {
  port: ink.primary,
  plant: "#475569",
  icd: reference,
  other: "#9CA3AF",
  label: ink.primary,
  halo: "#FFFFFF",
  idleEdge: "#9CA3AF",
  road: mode.ROAD,
  rail: mode.RAIL,
  restricted: status.warning,
  restrictedRing: "#FEF3C7",
  disrupted: brand.coral,
  disruptedRing: brand.coralSoft,
  mitigated: status.good,
  mitigatedRing: brand.greenSoft,
};

interface CorridorMapProps {
  entities: CanonicalEntity[];
  baseEdges: NetworkEdgeSummary[];
  planNodes: CytoscapeNode[];
  planEdges: CytoscapeEdge[];
  events?: DisruptionEvent[];
  activeEvent?: DisruptionEvent | null;
  activeScenarioSummary?: DashboardPayload["event_summary"] | null;
  vulnerabilityByNode?: Record<string, VulnerabilityNodeRow>;
  showSpofHeatmap?: boolean;
  onSelectNode?: (nodeId: string) => void;
  /** Render flush inside a parent card (no own border / radius / shadow). */
  embedded?: boolean;
}

interface InspectedElement {
  kind: "node" | "edge";
  title: string;
  subtitle: string;
  details: Array<{ label: string; value: string }>;
}

type ViewMode = "india_map" | "cytoscape";
type TileStyle = "dark" | "voyager";

const MAP_SCALE = 155;

export function CorridorMap({
  entities,
  baseEdges,
  planNodes,
  planEdges,
  events = [],
  activeEvent = null,
  activeScenarioSummary = null,
  vulnerabilityByNode,
  showSpofHeatmap = false,
  onSelectNode,
  embedded = false,
}: CorridorMapProps) {
  const leafletContainerRef = useRef<HTMLDivElement | null>(null);
  const leafletMapRef = useRef<L.Map | null>(null);
  const baseLayerGroupRef = useRef<L.LayerGroup | null>(null);
  const overlayGroupRef = useRef<L.LayerGroup | null>(null);

  const cyContainerRef = useRef<HTMLDivElement | null>(null);
  const cyRef = useRef<Core | null>(null);
  const onSelectNodeRef = useRef(onSelectNode);
  onSelectNodeRef.current = onSelectNode;

  const [viewMode, setViewMode] = useState<ViewMode>("india_map");
  const didInitialFitRef = useRef(false);
  const lastFocusedScenarioRef = useRef<string>("");
  // Bounds of the automatic framing; re-applied on resize until the user pans or zooms.
  const autoFitBoundsRef = useRef<L.LatLngBounds | null>(null);
  const userMovedMapRef = useRef(false);
  const [tileStyle, setTileStyle] = useState<TileStyle>("dark");
  const [activeOnly, setActiveOnly] = useState(true);
  const [disruptedOnly, setDisruptedOnly] = useState(false);
  const [inspected, setInspected] = useState<InspectedElement | null>(null);

  const entityById = useMemo(() => {
    const map = new Map<string, CanonicalEntity>();
    for (const ent of entities) {
      map.set(ent.id, ent);
    }
    return map;
  }, [entities]);

  const activePrimaryId =
    activeEvent?.primary_entity_id ??
    activeScenarioSummary?.primary_entity_id ??
    null;
  const activeHeadline =
    activeEvent?.raw_headline ?? activeScenarioSummary?.headline ?? null;
  const activeSeverity =
    activeEvent?.severity ?? activeScenarioSummary?.severity ?? null;
  const activeDurationDays =
    activeEvent?.estimated_duration_days ??
    activeScenarioSummary?.duration_days ??
    null;
  const activeEventKey = `${activeEvent?.event_id ?? activeScenarioSummary?.event_id ?? activePrimaryId ?? "none"}:${planNodes.length}`;

  const {
    filteredNodes,
    filteredEdges,
    hasFlows,
    nodeLookup,
  } = useMemo(() => {
    const hasPlanData = planNodes.length > 0 && planEdges.length > 0;
    const activePrimaryIds = new Set<string>();
    const activePrimarySeverity = new Map<string, number>();
    const activeAffectedIds = new Set<string>();
    const mitigatedPrimaryIds = new Set<string>();
    const mitigatedCoveredIds = new Set<string>();

    if (activePrimaryId && activeEvent?.status !== "MITIGATED") {
      activePrimaryIds.add(activePrimaryId);
      activePrimarySeverity.set(activePrimaryId, activeSeverity ?? 0.75);
      activeAffectedIds.add(activePrimaryId);
      for (const aid of activeEvent?.affected_entity_ids ?? []) {
        activeAffectedIds.add(aid);
      }
    }

    for (const ev of events) {
      if (ev.status === "MITIGATED") {
        mitigatedPrimaryIds.add(ev.primary_entity_id);
        mitigatedCoveredIds.add(ev.primary_entity_id);
        for (const aid of ev.affected_entity_ids) {
          mitigatedCoveredIds.add(aid);
        }
      } else if (ev.status === "NEW" || ev.status === "UPDATED") {
        activePrimaryIds.add(ev.primary_entity_id);
        activePrimarySeverity.set(
          ev.primary_entity_id,
          Math.max(activePrimarySeverity.get(ev.primary_entity_id) ?? 0, ev.severity)
        );
        activeAffectedIds.add(ev.primary_entity_id);
        for (const aid of ev.affected_entity_ids) {
          activeAffectedIds.add(aid);
        }
      }
    }

    const baseNodes: CytoscapeNode[] = hasPlanData
      ? planNodes
      : entities.map((e) => ({
        data: {
          id: e.id,
          label: e.name,
          entity_type: e.entity_type,
          lat: e.latitude,
          lon: e.longitude,
          region: e.region,
          capacity_multiplier: 1.0,
          status: "NORMAL",
        },
      }));

    const rawNodes: CytoscapeNode[] = baseNodes.map((node) => {
      const nid = node.data.id;
      let status = node.data.status;
      if (nid === activePrimaryId && activeEvent?.status !== "MITIGATED") {
        status = "DISRUPTED";
      } else if (activePrimaryIds.has(nid)) {
        const primarySev = activePrimarySeverity.get(nid) ?? 0.6;
        status = primarySev >= 0.7 || status === "DISRUPTED" ? "DISRUPTED" : "RESTRICTED";
      } else if (activeAffectedIds.has(nid)) {
        // Keep active spillover status computed by Stage B
        if (status === "NORMAL" || status === "MITIGATED") {
          status = "RESTRICTED";
        }
      } else if (hasPlanData && (status === "DISRUPTED" || status === "RESTRICTED")) {
        // Preserve Stage B cascade spillover computed for the current plan
      } else if (
        mitigatedPrimaryIds.has(nid) ||
        (mitigatedCoveredIds.has(nid) && activePrimaryIds.size === 0)
      ) {
        status = "MITIGATED";
      }
      return status === node.data.status
        ? node
        : { ...node, data: { ...node.data, status } };
    });

    const rawEdges: CytoscapeEdge[] = hasPlanData
      ? planEdges
      : baseEdges.map((edge) => ({
        data: {
          id: edge.id,
          source: edge.source,
          target: edge.target,
          mode: edge.mode,
          distance_km: edge.distance_km,
          capacity_multiplier: 1.0,
          freight_flow_teu: 0,
        },
      }));

    const lookup = new Map<string, CytoscapeNode["data"]>();
    for (const n of rawNodes) {
      lookup.set(n.data.id, n.data);
    }

    const anyActiveFlows = rawEdges.some((e) => (e.data.freight_flow_teu ?? 0) > 0);

    if (disruptedOnly) {
      const onlyDisruptedNodes = rawNodes.filter(
        (node) =>
          node.data.status === "DISRUPTED" || node.data.status === "RESTRICTED"
      );
      const disruptedIdSet = new Set(onlyDisruptedNodes.map((n) => n.data.id));
      const disruptedEdges = rawEdges.filter(
        (edge) =>
          disruptedIdSet.has(edge.data.source) &&
          disruptedIdSet.has(edge.data.target)
      );

      return {
        filteredNodes: onlyDisruptedNodes,
        filteredEdges: disruptedEdges,
        hasFlows: anyActiveFlows,
        nodeLookup: lookup,
      };
    }

    const keepActiveNodes = new Set<string>();

    const keptEdges = rawEdges.filter((edge) => {
      const flow = Number(edge.data.freight_flow_teu ?? 0);
      const disrupted = Number(edge.data.capacity_multiplier ?? 1) < 0.99;
      if (!activeOnly || !anyActiveFlows) {
        return true;
      }
      if (flow > 0 || disrupted) {
        keepActiveNodes.add(edge.data.source);
        keepActiveNodes.add(edge.data.target);
        return true;
      }
      return false;
    });

    const keptNodes = rawNodes.filter((node) => {
      if (!activeOnly || !anyActiveFlows) {
        return true;
      }
      return (
        keepActiveNodes.has(node.data.id) ||
        node.data.status !== "NORMAL" ||
        node.data.entity_type === "PORT"
      );
    });

    return {
      filteredNodes: keptNodes,
      filteredEdges: keptEdges,
      hasFlows: anyActiveFlows,
      nodeLookup: lookup,
    };
  }, [entities, baseEdges, planNodes, planEdges, events, activeOnly, disruptedOnly, activePrimaryId, activeSeverity, activeEvent]);

  // ---------------------------------------------------------------------------
  // 1. Real Interactive India Map (Leaflet)
  // ---------------------------------------------------------------------------
  useEffect(() => {
    if (viewMode !== "india_map") {
      if (leafletMapRef.current) {
        leafletMapRef.current.remove();
        leafletMapRef.current = null;
        baseLayerGroupRef.current = null;
        overlayGroupRef.current = null;
        didInitialFitRef.current = false;
        autoFitBoundsRef.current = null;
        userMovedMapRef.current = false;
      }
      return;
    }

    const container = leafletContainerRef.current;
    if (!container) return;

    if (!leafletMapRef.current) {
      const map = L.map(container, {
        center: [21.5, 78.5],
        zoom: 5,
        minZoom: 4,
        // Fractional zoom so fitBounds frames India tightly instead of snapping out to zoom 4.
        zoomSnap: 0.25,
        zoomDelta: 0.5,
        maxZoom: 14,
        zoomControl: true,
        attributionControl: true,
      });

      const baseGroup = L.layerGroup().addTo(map);
      const layerGroup = L.layerGroup().addTo(map);
      // Leaflet caches its container size; keep it in sync with responsive layout changes.
      const resizeObserver = new ResizeObserver(() => {
        map.invalidateSize();
        if (autoFitBoundsRef.current && !userMovedMapRef.current) {
          map.fitBounds(autoFitBoundsRef.current, { animate: false });
        }
      });
      resizeObserver.observe(container);
      map.on("dragstart", () => {
        userMovedMapRef.current = true;
      });
      container.addEventListener("wheel", () => {
        userMovedMapRef.current = true;
      }, { passive: true });
      map.on("unload", () => resizeObserver.disconnect());
      leafletMapRef.current = map;
      baseLayerGroupRef.current = baseGroup;
      overlayGroupRef.current = layerGroup;
    }

    const baseGroup = baseLayerGroupRef.current;
    if (!baseGroup) return;
    baseGroup.clearLayers();

    if (tileStyle === "dark") {
      L.tileLayer(
        "https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Light_Gray_Base/MapServer/tile/{z}/{y}/{x}",
        {
          maxZoom: 16,
          attribution: "Tiles &copy; Esri — Light Gray Canvas",
        }
      ).addTo(baseGroup);
      L.tileLayer(
        "https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Light_Gray_Reference/MapServer/tile/{z}/{y}/{x}",
        {
          maxZoom: 16,
        }
      ).addTo(baseGroup);
    } else {
      L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
        maxZoom: 19,
        attribution: "&copy; OpenStreetMap contributors",
      }).addTo(baseGroup);
    }
  }, [viewMode, tileStyle]);

  // Render corridors and facility markers on Leaflet overlay group
  useEffect(() => {
    if (viewMode !== "india_map") return;
    const map = leafletMapRef.current;
    const group = overlayGroupRef.current;
    if (!map || !group) return;

    group.clearLayers();

    // Draw edges first (background links -> road flows -> rail flows)
    const sortedEdges = [...filteredEdges].sort(
      (a, b) => Number(a.data.freight_flow_teu ?? 0) - Number(b.data.freight_flow_teu ?? 0)
    );

    for (const edge of sortedEdges) {
      const src = nodeLookup.get(edge.data.source);
      const dst = nodeLookup.get(edge.data.target);
      if (!src || !dst) continue;

      const flow = Number(edge.data.freight_flow_teu ?? 0);
      const isRail = String(edge.data.mode || "").toUpperCase().includes("RAIL");
      const disrupted = Number(edge.data.capacity_multiplier ?? 1) < 0.99;

      let color = MAP.idleEdge;
      let weight = 1.3;
      let opacity = 0.42;
      let dashArray: string | undefined = undefined;

      if (flow > 0) {
        color = isRail ? MAP.rail : MAP.road;
        weight = Math.min(7, Math.max(2.8, 2.2 + flow / 700));
        opacity = 0.92;
        dashArray = isRail ? "7 5" : undefined;
      } else if (disrupted) {
        color = MAP.restricted;
        weight = 2.0;
        opacity = 0.72;
        dashArray = "4 4";
      }

      const line = L.polyline(
        [
          [src.lat, src.lon],
          [dst.lat, dst.lon],
        ],
        { color, weight, opacity, dashArray }
      );

      if (flow > 0 || disrupted) {
        line.bindTooltip(
          `<strong>${src.label} -&gt; ${dst.label}</strong><br/>Mode: ${edge.data.mode} · Flow: ${flow.toFixed(1)} TEU/d`,
          { sticky: true, className: "asci-map-tooltip" }
        );
      }

      line.on("click", () => {
        setInspected({
          kind: "edge",
          title: `${src.label} -> ${dst.label}`,
          subtitle: `${edge.data.source} -> ${edge.data.target} · ${edge.data.mode}`,
          details: [
            { label: "Distance", value: `${Number(edge.data.distance_km ?? 0).toFixed(1)} km` },
            {
              label: "Link Capacity",
              value: `${(Number(edge.data.capacity_multiplier ?? 1) * 100).toFixed(0)}%`,
            },
            {
              label: "Allocated Freight",
              value: `${flow.toFixed(1)} TEU/day`,
            },
          ],
        });
      });

      line.addTo(group);
    }

    // Draw nodes on top
    for (const node of filteredNodes) {
      const d = node.data;
      let fill = MAP.other;
      let radius = 4.5;
      let stroke = MAP.halo;
      let strokeWeight = 1.5;

      if (d.entity_type === "PORT") {
        fill = MAP.port;
        radius = 7.5;
      } else if (d.entity_type === "PLANT") {
        fill = MAP.plant;
        radius = 6.5;
      } else if (d.entity_type === "ICD" || d.entity_type === "CFS") {
        fill = MAP.icd;
        radius = 5.5;
      }

        const spofRow = showSpofHeatmap && vulnerabilityByNode ? vulnerabilityByNode[String(d.id)] : undefined;
        if (spofRow) {
          if (spofRow.spof_tier === "CRITICAL") {
            fill = "#B91C1C";
            radius = 11.5;
            stroke = "#FEE2E2";
            strokeWeight = 3;
          } else if (spofRow.spof_tier === "HIGH") {
            fill = "#D97706";
            radius = 9.5;
            stroke = "#FEF3C7";
            strokeWeight = 2.5;
          } else if (spofRow.spof_tier === "MODERATE") {
            fill = "#0284C7";
            radius = 8;
            stroke = "#E0F2FE";
            strokeWeight = 2;
          } else {
            fill = "#059669";
            radius = 7;
            stroke = "#D1FAE5";
            strokeWeight = 2;
          }
        } else if (d.status === "RESTRICTED") {
          fill = MAP.restricted;
          radius = 9;
          stroke = MAP.restrictedRing;
          strokeWeight = 2.5;
        } else if (d.status === "DISRUPTED") {
          fill = MAP.disrupted;
          radius = 10.5;
          stroke = MAP.disruptedRing;
          strokeWeight = 3;
        } else if (d.status === "MITIGATED") {
          fill = MAP.mitigated;
          radius = 9;
          stroke = MAP.mitigatedRing;
          strokeWeight = 2.5;
        }

        const isEpicenter = d.id === activePrimaryId;
          const showSpofHalo = spofRow && (spofRow.spof_tier === "CRITICAL" || spofRow.spof_tier === "HIGH");
          if (d.status === "DISRUPTED" || d.status === "RESTRICTED" || d.status === "MITIGATED" || isEpicenter || showSpofHalo) {
            L.circleMarker([d.lat, d.lon], {
              radius: radius + (isEpicenter || spofRow?.spof_tier === "CRITICAL" ? 11 : 7),
              color: isEpicenter ? MAP.disrupted : fill,
              weight: isEpicenter ? 2.2 : 1.5,
              opacity: isEpicenter ? 0.85 : 0.65,
              fillColor: fill,
              fillOpacity: isEpicenter ? 0.2 : 0.14,
              interactive: false,
            }).addTo(group);
          }

          const marker = L.circleMarker([d.lat, d.lon], {
            radius: isEpicenter ? Math.max(radius, 11.5) : radius,
            color: stroke,
            weight: strokeWeight,
            fillColor: fill,
            fillOpacity: 0.95,
          });

          const spofTooltipLine = spofRow
            ? `<br/><span style='font-weight:700;color:${fill};'>SPOF ${spofRow.spof_tier} (${spofRow.criticality_score}/100)</span> · +$${Math.round(spofRow.cost_surge_usd).toLocaleString()}/d surge`
            : "";
          marker.bindTooltip(
            `${isEpicenter ? "<span style='color:#C94A38;font-weight:700;'>ACTIVE SCENARIO EPICENTER</span><br/>" : ""}<strong>${d.label}</strong><br/>${d.entity_type} · ${d.region} · ${d.status}${spofTooltipLine}`,
            { direction: "top", offset: [0, -6], className: "asci-map-tooltip" }
          );

          marker.on("click", () => {
            const fullEnt = entityById.get(String(d.id));
            onSelectNodeRef.current?.(String(d.id));
            setInspected({
              kind: "node",
              title: String(d.label || d.id),
              subtitle: `${d.id} · ${d.entity_type} · ${d.region}`,
              details: [
                { label: "Operational Status", value: String(d.status) },
                {
                  label: "Capacity Multiplier",
                  value: `${(Number(d.capacity_multiplier ?? 1) * 100).toFixed(0)}%`,
                },
                {
                  label: "Coordinates",
                  value: `${Number(d.lat).toFixed(3)}, ${Number(d.lon).toFixed(3)}`,
                },
                ...(fullEnt?.daily_capacity_teu
                  ? [{ label: "Port Capacity", value: `${fullEnt.daily_capacity_teu} TEU/d` }]
                  : []),
                ...(fullEnt?.daily_demand_teu
                  ? [{ label: "Plant Demand", value: `${fullEnt.daily_demand_teu} TEU/d` }]
                  : []),
              ],
            });
          });

          marker.addTo(group);
          if (isEpicenter) {
            marker.openTooltip();
          }
        }

        // Frame on active scenario change, or initial draw.
        const scenarioChanged = activeEventKey !== "none:0" && lastFocusedScenarioRef.current !== activeEventKey;
        if (scenarioChanged && activePrimaryId) {
          const scenarioNodes = filteredNodes.filter(
            (n) => n.data.id === activePrimaryId || n.data.status === "DISRUPTED" || n.data.status === "RESTRICTED"
          );
          if (scenarioNodes.length > 0) {
            const bounds = L.latLngBounds(scenarioNodes.map((n) => [n.data.lat, n.data.lon] as [number, number]));
            autoFitBoundsRef.current = bounds.pad(0.25);
            userMovedMapRef.current = false;
            map.fitBounds(autoFitBoundsRef.current, { maxZoom: scenarioNodes.length === 1 ? 7 : 8.5, animate: true });
            didInitialFitRef.current = true;
            lastFocusedScenarioRef.current = activeEventKey;
          }
        } else if (filteredNodes.length > 0 && (!hasFlows || !didInitialFitRef.current)) {
          const bounds = L.latLngBounds(
            filteredNodes.map((n) => [n.data.lat, n.data.lon] as [number, number])
          );
          autoFitBoundsRef.current = bounds.pad(0.08);
          map.fitBounds(autoFitBoundsRef.current, { animate: false });
          didInitialFitRef.current = true;
        }
}, [viewMode, filteredNodes, filteredEdges, nodeLookup, entityById, hasFlows, activePrimaryId, activeEventKey, showSpofHeatmap, vulnerabilityByNode]);

// Cleanup Leaflet on unmount
useEffect(() => {
  return () => {
    leafletMapRef.current?.remove();
    leafletMapRef.current = null;
  };
}, []);

// ---------------------------------------------------------------------------
// 2. Optional Cytoscape.js Pure Graph Topology View
// ---------------------------------------------------------------------------
useEffect(() => {
  if (viewMode !== "cytoscape") {
    cyRef.current?.destroy();
    cyRef.current = null;
    return;
  }

  const el = cyContainerRef.current;
  if (!el) return;

  cyRef.current?.destroy();

  const cyElements: ElementDefinition[] = [
    ...filteredNodes.map((n) => ({
      group: "nodes" as const,
      data: {
        ...n.data,
        isActivePrimary: n.data.id === activePrimaryId ? "yes" : "no",
        shortLabel: n.data.label.split(" ").slice(0, 2).join(" "),
      },
      position: {
        x: (Number(n.data.lon) - 78.2) * MAP_SCALE,
        y: (11.8 - Number(n.data.lat)) * MAP_SCALE,
      },
    })),
    ...filteredEdges.map((e) => ({
      group: "edges" as const,
      data: {
        ...e.data,
        isRail: String(e.data.mode || "").toUpperCase().includes("RAIL") ? "yes" : "no",
        hasFlow: Number(e.data.freight_flow_teu ?? 0) > 0 ? "yes" : "no",
      },
    })),
  ];

  const cy = cytoscape({
    container: el,
    elements: cyElements,
    layout: { name: "preset" },
    minZoom: 0.35,
    maxZoom: 4.5,
    wheelSensitivity: 0.2,
    style: [
      {
        selector: "node",
        style: {
          label: "data(shortLabel)",
          color: MAP.label,
          "font-size": 9,
          "font-weight": 600,
          "text-valign": "bottom",
          "text-margin-y": 4,
          "text-outline-width": 2,
          "text-outline-color": MAP.halo,
          width: 14,
          height: 14,
          "background-color": MAP.other,
          "border-width": 1.5,
          "border-color": MAP.halo,
        },
      },
      {
        selector: 'node[entity_type="PORT"]',
        style: { "background-color": MAP.port, width: 20, height: 20, shape: "diamond" },
      },
      {
        selector: 'node[entity_type="PLANT"]',
        style: { "background-color": MAP.plant, width: 17, height: 17 },
      },
      {
        selector: 'node[entity_type="ICD"], node[entity_type="CFS"]',
        style: { "background-color": MAP.icd, width: 13, height: 13 },
      },
      {
        selector: 'node[status="RESTRICTED"]',
        style: {
          "background-color": MAP.restricted,
          width: 24,
          height: 24,
          "border-width": 2.5,
          "border-color": MAP.restrictedRing,
        },
      },
      {
        selector: 'node[status="DISRUPTED"]',
        style: {
          "background-color": MAP.disrupted,
          width: 26,
          height: 26,
          "border-width": 3,
          "border-color": MAP.disruptedRing,
        },
      },
      {
        selector: 'node[isActivePrimary="yes"]',
        style: {
          "background-color": MAP.disrupted,
          width: 32,
          height: 32,
          "border-width": 4.5,
          "border-color": MAP.halo,
          "font-size": 10.5,
          "z-index": 30,
        },
      },
      {
        selector: 'node[status="MITIGATED"]',
        style: {
          "background-color": MAP.mitigated,
          width: 24,
          height: 24,
          "border-width": 2.5,
          "border-color": MAP.mitigatedRing,
        },
      },
      {
        selector: "edge",
        style: {
          width: 1.1,
          "line-color": MAP.idleEdge,
          "target-arrow-color": MAP.idleEdge,
          "target-arrow-shape": "triangle",
          "arrow-scale": 0.65,
          "curve-style": "bezier",
          opacity: 0.4,
        },
      },
      {
        selector: 'edge[hasFlow="yes"]',
        style: {
          width: 3.4,
          "line-color": MAP.road,
          "target-arrow-color": MAP.road,
          opacity: 0.96,
          "z-index": 20,
        },
      },
      {
        selector: 'edge[hasFlow="yes"][isRail="yes"]',
        style: {
          width: 4.0,
          "line-color": MAP.rail,
          "target-arrow-color": MAP.rail,
          "line-style": "dashed",
          opacity: 0.98,
          "z-index": 25,
        },
      },
    ],
  });

  cy.on("tap", "node", (evt) => {
    const nodeData = evt.target.data();
    const clickedId = String(nodeData.id || "");
    if (clickedId) {
      onSelectNodeRef.current?.(clickedId);
    }
  });

  cy.fit(undefined, 36);
  cyRef.current = cy;

  return () => {
    cy.destroy();
    cyRef.current = null;
  };
}, [viewMode, filteredNodes, filteredEdges, activePrimaryId]);

// ---------------------------------------------------------------------------
// Zoom Handlers (work across both India Map & Cytoscape Graph)
// ---------------------------------------------------------------------------
const zoomAllIndia = () => {
  if (viewMode === "india_map" && leafletMapRef.current) {
    leafletMapRef.current.setView([20.5, 79.0], 4.5);
  } else {
    cyRef.current?.fit(undefined, 36);
  }
};

const zoomSouthCorridor = () => {
  if (viewMode === "india_map" && leafletMapRef.current) {
    if (filteredNodes.length > 0) {
      const bounds = L.latLngBounds(
        filteredNodes.map((n) => [n.data.lat, n.data.lon] as [number, number])
      );
      leafletMapRef.current.fitBounds(bounds.pad(0.14));
    } else {
      leafletMapRef.current.setView([21.5, 78.5], 5);
    }
  } else {
    cyRef.current?.fit(undefined, 36);
  }
};

const focusActiveScenario = () => {
  const scenarioNodes = filteredNodes.filter(
    (n) =>
      n.data.id === activePrimaryId ||
      n.data.status === "DISRUPTED" ||
      n.data.status === "RESTRICTED"
  );
  if (viewMode === "india_map" && leafletMapRef.current && scenarioNodes.length > 0) {
    const bounds = L.latLngBounds(
      scenarioNodes.map((n) => [n.data.lat, n.data.lon] as [number, number])
    );
    leafletMapRef.current.fitBounds(bounds.pad(0.25), { maxZoom: scenarioNodes.length === 1 ? 7 : 8.5 });
  } else if (viewMode === "cytoscape" && cyRef.current) {
    const targets = cyRef.current.nodes('[isActivePrimary="yes"], [status="DISRUPTED"], [status="RESTRICTED"]');
    if (targets.length > 0) {
      cyRef.current.fit(targets, 48);
    } else {
      cyRef.current.fit(undefined, 36);
    }
  }
};

const zoomDisrupted = () => {
  const next = !disruptedOnly;
  setDisruptedOnly(next);
  if (next) {
    const affected = (planNodes.length > 0 ? planNodes : filteredNodes).filter(
      (n) =>
        n.data.id === activePrimaryId ||
        n.data.status === "DISRUPTED" ||
        n.data.status === "RESTRICTED" ||
        events.some(
          (ev) =>
            ev.primary_entity_id === n.data.id &&
            (ev.status === "NEW" || ev.status === "UPDATED")
        )
    );
    if (viewMode === "india_map" && leafletMapRef.current) {
      if (affected.length > 0) {
        const bounds = L.latLngBounds(
          affected.map((n) => [n.data.lat, n.data.lon] as [number, number])
        );
        leafletMapRef.current.fitBounds(bounds.pad(0.4), { maxZoom: 9 });
      }
    } else if (viewMode === "cytoscape" && cyRef.current) {
      cyRef.current.fit(undefined, 48);
    }
  } else {
    zoomSouthCorridor();
  }
};

return (
  <section className={`overflow-hidden bg-white ${embedded ? "" : "rounded-xl border border-paper-line shadow-card"}`}>
    <div className="flex flex-wrap items-center justify-between gap-2 border-b border-light-border bg-light-elevated px-4 py-2.5 dark:border-dark-border dark:bg-dark-surface">
      <div className="flex items-center gap-2">
        <Compass className="h-4 w-4 text-google-blue" />
        <h2 className="text-xs font-bold uppercase tracking-wider text-light-text-primary dark:text-dark-text-primary">
          India Corridor Geospatial Map & Reallocated Flows
        </h2>
        <span className="rounded-full bg-white dark:bg-dark-elevated px-2 py-0.5 text-[11px] font-medium text-light-text-secondary dark:text-dark-text-secondary border border-light-border dark:border-dark-border">
          {filteredNodes.length} nodes · {filteredEdges.length} links
        </span>
      </div>

      <div className="flex flex-wrap items-center gap-1.5">
        {/* Map vs Cytoscape View Switcher */}
        <div className="inline-flex rounded-md border border-light-border dark:border-dark-border bg-white dark:bg-dark-bg p-0.5">
          <button
            type="button"
            onClick={() => setViewMode("india_map")}
            className={`inline-flex items-center gap-1 rounded px-2 py-0.5 text-[11px] font-semibold transition ${viewMode === "india_map"
                ? "bg-google-blue text-white shadow-xs"
                : "text-light-text-secondary dark:text-dark-text-secondary hover:text-light-text-primary dark:hover:text-dark-text-primary"
              }`}
          >
            <MapIcon className="h-3 w-3" />
            India Map
          </button>
          <button
            type="button"
            onClick={() => setViewMode("cytoscape")}
            className={`inline-flex items-center gap-1 rounded px-2 py-0.5 text-[11px] font-semibold transition ${viewMode === "cytoscape"
                ? "bg-google-blue text-white shadow-xs"
                : "text-light-text-secondary dark:text-dark-text-secondary hover:text-light-text-primary dark:hover:text-dark-text-primary"
              }`}
          >
            <Network className="h-3 w-3" />
            Graph
          </button>
        </div>

        {viewMode === "india_map" && (
          <button
            type="button"
            onClick={() =>
              setTileStyle((prev) => (prev === "dark" ? "voyager" : "dark"))
            }
            className="rounded-md border border-light-border bg-white px-2 py-1 text-[11px] font-semibold text-light-text-secondary hover:text-light-text-primary hover:border-google-blue/40 dark:border-dark-border dark:bg-dark-surface dark:text-dark-text-secondary dark:hover:text-dark-text-primary dark:hover:border-google-blue/40 transition"
          >
            {tileStyle === "dark" ? "Canvas Tiles" : "Street Tiles"}
          </button>
        )}

        {hasFlows && (
          <button
            type="button"
            onClick={() => setActiveOnly((prev) => !prev)}
            className={`inline-flex items-center gap-1 rounded-md border px-2 py-1 text-[11px] font-semibold transition ${activeOnly
                ? "border-google-blue/40 bg-google-blue/15 text-google-blue"
                : "border-light-border bg-white text-light-text-secondary hover:text-light-text-primary dark:border-dark-border dark:bg-dark-surface dark:text-dark-text-secondary dark:hover:text-dark-text-primary"
              }`}
          >
            {activeOnly ? <Eye className="h-3 w-3" /> : <EyeOff className="h-3 w-3" />}
            {activeOnly ? "Active Only" : "All Links"}
          </button>
        )}

        <button
          type="button"
          onClick={zoomAllIndia}
          className="inline-flex items-center gap-1 rounded-md border border-light-border bg-white px-2 py-1 text-[11px] font-semibold text-light-text-secondary hover:text-light-text-primary hover:border-google-blue/40 dark:border-dark-border dark:bg-dark-surface dark:text-dark-text-secondary dark:hover:text-dark-text-primary transition"
        >
          <Globe className="h-3 w-3 text-google-blue" />
          All India
        </button>
        <button
          type="button"
          onClick={zoomSouthCorridor}
          className="inline-flex items-center gap-1 rounded-md border border-light-border bg-white px-2 py-1 text-[11px] font-semibold text-light-text-secondary hover:text-light-text-primary hover:border-google-blue/40 dark:border-dark-border dark:bg-dark-surface dark:text-dark-text-secondary dark:hover:text-dark-text-primary transition"
        >
          <Maximize2 className="h-3 w-3" />
          Fit network
        </button>
        <button
          type="button"
          onClick={zoomDisrupted}
          aria-pressed={disruptedOnly}
          className={`inline-flex items-center gap-1 rounded-md border px-2 py-1 text-[11px] font-semibold transition ${disruptedOnly
              ? "border-google-red/60 bg-rose-50 text-google-red shadow-xs dark:bg-rose-950/50 dark:border-rose-700"
              : "border-light-border bg-white text-light-text-secondary hover:text-google-red hover:border-google-red/40 dark:border-dark-border dark:bg-dark-surface dark:text-dark-text-secondary dark:hover:text-google-red dark:hover:border-google-red/40"
            }`}
        >
          <Focus className="h-3 w-3 text-google-red" />
          {disruptedOnly ? "Disrupted Only" : "Disrupted"}
        </button>
      </div>
    </div>

    {activePrimaryId && (
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-paper-line bg-lime-soft/45 px-4 py-2 text-[11.5px]">
        <div className="flex min-w-0 flex-wrap items-center gap-2">
          <span className="inline-flex items-center gap-1.5 rounded-full bg-brick/15 px-2.5 py-0.5 font-mono text-[10px] font-bold uppercase text-brick">
            <span className="h-1.5 w-1.5 rounded-full bg-brick" />
            Active Scenario
          </span>
          <span className="font-semibold text-ink-primary truncate">
            {entityById.get(activePrimaryId)?.name ?? activePrimaryId}
          </span>
          {activeHeadline && (
            <span className="truncate text-ink-secondary">
              — {activeHeadline}
            </span>
          )}
          {activeSeverity !== null && (
            <span className="font-mono text-[10.5px] text-ink-muted">
              · {Math.round(activeSeverity * 100)}% sev
              {activeDurationDays !== null ? ` · ${activeDurationDays}d` : ""}
            </span>
          )}
        </div>
        <button
          type="button"
          onClick={focusActiveScenario}
          className="inline-flex shrink-0 items-center gap-1 rounded-full border border-olive-600/30 bg-paper-card px-2.5 py-0.5 text-[11px] font-semibold text-olive-600 transition hover:bg-paper-hover"
        >
          <Focus className="h-3 w-3" />
          Focus Epicenter
        </button>
      </div>
    )}

    <div className="relative">
      {viewMode === "india_map" ? (
        <div ref={leafletContainerRef} className="z-10 h-[480px] w-full" />
      ) : (
        <div
          ref={cyContainerRef}
          className="h-[480px] w-full bg-paper-sunk"
        />
      )}

      {disruptedOnly && filteredNodes.length === 0 && (
        <div className="pointer-events-none absolute inset-x-0 top-4 z-[440] flex justify-center px-4">
          <div className="pointer-events-auto flex items-center gap-2 rounded-full border border-emerald-300 bg-white/95 px-3.5 py-1.5 text-xs font-medium text-emerald-800 shadow-md dark:border-emerald-800 dark:bg-dark-elevated/95 dark:text-emerald-300">
            <span>No active disrupted nodes right now.</span>
            <button
              type="button"
              onClick={() => setDisruptedOnly(false)}
              className="font-bold underline hover:no-underline"
            >
              Show all nodes
            </button>
          </div>
        </div>
      )}

      {inspected && (
        <div className="absolute bottom-3 right-3 z-[450] w-72 rounded-lg border border-light-border bg-white p-3 shadow-xl dark:border-dark-border dark:bg-dark-elevated">
          <div className="flex items-start justify-between gap-2">
            <div>
              <div className="text-[10px] font-bold uppercase tracking-wider text-google-blue">
                {inspected.kind === "node" ? "Facility Node" : "Corridor Link"}
              </div>
              <div className="text-xs font-bold text-light-text-primary dark:text-dark-text-primary">{inspected.title}</div>
              <div className="font-mono text-[10px] text-light-text-muted dark:text-dark-text-muted">{inspected.subtitle}</div>
            </div>
            <button
              type="button"
              onClick={() => setInspected(null)}
              className="rounded px-1.5 py-0.5 text-xs text-light-text-muted hover:bg-light-elevated hover:text-light-text-primary dark:text-dark-text-muted dark:hover:bg-dark-surface dark:hover:text-dark-text-primary"
            >
              ✕
            </button>
          </div>
          <div className="mt-2 space-y-1 border-t border-light-border dark:border-dark-border pt-2">
            {inspected.details.map((row) => (
              <div key={row.label} className="flex justify-between gap-2 text-[11px]">
                <span className="text-light-text-muted dark:text-dark-text-muted">{row.label}</span>
                <span className="font-mono font-semibold text-light-text-primary dark:text-dark-text-primary">{row.value}</span>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>

    <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5 border-t border-light-border bg-light-elevated px-4 py-2 text-[11px] text-light-text-secondary dark:border-dark-border dark:bg-dark-surface dark:text-dark-text-secondary">
      <span className="inline-flex items-center gap-1.5">
        <span className="h-2.5 w-2.5 rounded-full bg-ink-primary" /> Port
      </span>
      <span className="inline-flex items-center gap-1.5">
        <span className="h-2.5 w-2.5 rounded-full bg-slate-600" /> Assembly plant
      </span>
      <span className="inline-flex items-center gap-1.5">
        <span className="h-2.5 w-2.5 rounded-full bg-gray-400" /> ICD / CFS
      </span>
      <span className="inline-flex items-center gap-1.5">
        <span className="h-2.5 w-2.5 rounded-full bg-amber-600" /> Restricted (&lt;90%)
      </span>
      <span className="inline-flex items-center gap-1.5">
        <span className="h-2.5 w-2.5 rounded-full bg-brick" /> Disrupted (&lt;50%)
      </span>
      <span className="inline-flex items-center gap-1.5">
        <span className="h-0.5 w-4" style={{ backgroundColor: MAP.road }} /> Road flow
      </span>
      <span className="inline-flex items-center gap-1.5">
        <span className="h-0.5 w-4 border-t-2 border-dashed" style={{ borderColor: MAP.rail }} /> Intermodal rail flow
      </span>
      <span className="ml-auto text-[10px] text-light-text-muted dark:text-dark-text-muted">Click any marker or route to inspect</span>
    </div>
  </section>
);
}
