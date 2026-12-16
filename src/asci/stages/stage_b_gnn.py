"""
Tier-3 Pure-PyTorch Message-Passing Graph Neural Network Propagation (Workstream 5).

Learns directed multi-hop corridor cascade spillover (node dwell delays + soft capacity
attenuation) over active graph topologies without PyG C++ build dependencies.
Runs on CUDA when available or CPU (<10 ms inference) and blends safely with Tier-2 BPR
edge congestion ratios.
"""

from __future__ import annotations

import hashlib
import os
import random
import time
from datetime import UTC, datetime

try:
    import torch
    import torch.nn as nn
    HAS_TORCH = True
except ImportError:
    torch = None  # type: ignore[assignment]
    nn = None  # type: ignore[assignment]
    HAS_TORCH = False

from asci.core.contracts import OperatorResult, PipelineConfig
from asci.core.registry import CanonicalEntityRegistry, EntityType, get_canonical_registry
from asci.core.state import OperatorTraceItem, OperatorType, PipelineState
from asci.stages.stage_b_propagate import propagate_graph_context_tier2
from asci.uskl.graph_store import CorridorGraphStore

_GNN_CACHE: dict[tuple[str, int], CorridorPropagationGNN] = {}


def _resolve_gnn_device() -> str:
    if not HAS_TORCH:
        return "cpu"
    env_dev = (os.environ.get("ASCI_DEVICE") or "auto").strip().lower()
    if env_dev != "auto":
        return env_dev
    return "cuda" if torch.cuda.is_available() else "cpu"


_ModuleBase = nn.Module if HAS_TORCH else object  # type: ignore[misc]


class CorridorPropagationGNN(_ModuleBase):
    """
    2-layer directed edge-conditioned Graph Attention / Message-Passing network.

    Node features (8-D): [severity, is_port, is_icd, is_plant, norm_cap, norm_dem, in_deg, out_deg]
    Edge features (4-D): [is_rail, norm_dist, edge_mult, norm_transit]
    """

    def __init__(self, node_dim: int = 8, edge_dim: int = 4, hidden_dim: int = 24) -> None:
        if not HAS_TORCH:
            raise RuntimeError("PyTorch is required for CorridorPropagationGNN.")
        super().__init__()
        self.encoder = nn.Sequential(
            nn.Linear(node_dim, hidden_dim),
            nn.GELU(),
        )
        self.msg1 = nn.Linear(hidden_dim + edge_dim, hidden_dim)
        self.att1 = nn.Linear(hidden_dim * 2 + edge_dim, 1)
        self.norm1 = nn.LayerNorm(hidden_dim)

        self.msg2 = nn.Linear(hidden_dim + edge_dim, hidden_dim)
        self.att2 = nn.Linear(hidden_dim * 2 + edge_dim, 1)
        self.norm2 = nn.LayerNorm(hidden_dim)

        self.head = nn.Sequential(
            nn.Linear(hidden_dim + 1, 16),
            nn.ReLU(),
            nn.Linear(16, 2),  # [raw_delay_hrs, raw_cap_attenuation]
        )

    def _message_step(
        self,
        h: torch.Tensor,
        edge_src: torch.Tensor,
        edge_dst: torch.Tensor,
        edge_attr: torch.Tensor,
        msg_layer: nn.Linear,
        att_layer: nn.Linear,
        norm_layer: nn.LayerNorm,
    ) -> torch.Tensor:
        if edge_src.numel() == 0:
            return h
        h_u = h[edge_src]
        h_v = h[edge_dst]
        messages = torch.relu(msg_layer(torch.cat([h_u, edge_attr], dim=-1)))
        gates = torch.sigmoid(att_layer(torch.cat([h_u, h_v, edge_attr], dim=-1)))
        weighted = messages * gates
        agg = torch.zeros_like(h)
        agg.index_add_(0, edge_dst, weighted)
        return norm_layer(h + agg)

    def forward(
        self,
        node_x: torch.Tensor,
        edge_src: torch.Tensor,
        edge_dst: torch.Tensor,
        edge_attr: torch.Tensor,
    ) -> tuple[torch.Tensor, torch.Tensor]:
        """Return `(predicted_delay_hrs, predicted_attenuation_in_[0, 0.70])` per node."""
        h = self.encoder(node_x)
        h = self._message_step(h, edge_src, edge_dst, edge_attr, self.msg1, self.att1, self.norm1)
        h = self._message_step(h, edge_src, edge_dst, edge_attr, self.msg2, self.att2, self.norm2)
        out = self.head(torch.cat([h, node_x[:, :1]], dim=-1))
        delays = nn.functional.softplus(out[:, 0])
        attens = 0.70 * torch.sigmoid(out[:, 1])
        return delays, attens


def _build_graph_tensors(
    graph_store: CorridorGraphStore,
    registry: CanonicalEntityRegistry,
    affected_set: set[str],
    severity: float,
    base_edge_multipliers: dict[str, float],
    device: str,
) -> tuple[list[str], torch.Tensor, torch.Tensor, torch.Tensor, torch.Tensor]:
    node_ids = sorted(graph_store.get_all_nodes())
    idx_map = {nid: i for i, nid in enumerate(node_ids)}
    g = graph_store.graph

    in_degs = [g.in_degree(nid) for nid in node_ids]
    out_degs = [g.out_degree(nid) for nid in node_ids]
    max_deg = max([1, *in_degs, *out_degs])

    node_rows: list[list[float]] = []
    for i, nid in enumerate(node_ids):
        ent = registry.get(nid) if registry.validate_id(nid) else None
        etype = ent.entity_type if ent is not None else EntityType.CORRIDOR_JUNCTION
        cap = float(ent.capacity_teu_per_day or 0.0) if ent else 0.0
        dem = float(ent.daily_demand_teu or 0.0) if ent else 0.0
        node_rows.append(
            [
                float(severity) if nid in affected_set else 0.0,
                1.0 if etype == EntityType.PORT else 0.0,
                1.0 if etype == EntityType.ICD else 0.0,
                1.0 if etype == EntityType.PLANT else 0.0,
                min(1.0, cap / 15000.0),
                min(1.0, dem / 3000.0),
                in_degs[i] / float(max_deg),
                out_degs[i] / float(max_deg),
            ]
        )

    src_list: list[int] = []
    dst_list: list[int] = []
    edge_rows: list[list[float]] = []
    for u, v, attrs in graph_store.get_all_edges():
        if not attrs.get("active", True) or u not in idx_map or v not in idx_map:
            continue
        is_rail = 1.0 if "RAIL" in str(attrs.get("mode", "")).upper() else 0.0
        dist_norm = min(1.0, float(attrs.get("distance_km") or 100.0) / 1500.0)
        mult = float(base_edge_multipliers.get(f"{u}->{v}", 1.0))
        transit_norm = min(1.0, float(attrs.get("transit_time_hrs") or 2.0) / 48.0)
        src_list.append(idx_map[u])
        dst_list.append(idx_map[v])
        edge_rows.append([is_rail, dist_norm, mult, transit_norm])

    node_x = torch.tensor(node_rows, dtype=torch.float32, device=device)
    edge_src = torch.tensor(src_list, dtype=torch.long, device=device)
    edge_dst = torch.tensor(dst_list, dtype=torch.long, device=device)
    edge_attr = (
        torch.tensor(edge_rows, dtype=torch.float32, device=device)
        if edge_rows
        else torch.zeros((0, 4), dtype=torch.float32, device=device)
    )
    return node_ids, node_x, edge_src, edge_dst, edge_attr


def _get_or_train_gnn_for_graph(
    graph_store: CorridorGraphStore,
    registry: CanonicalEntityRegistry,
    seed: int = 42,
) -> CorridorPropagationGNN:
    """Return cached topology-calibrated `CorridorPropagationGNN` trained on synthetic BPR cascades."""
    node_ids = sorted(graph_store.get_all_nodes())
    edges = graph_store.get_all_edges()
    # Key on the static topology (not just its size): two networks with equal node/edge counts must not
    # share a model. Live attributes (transit time, capacity) are excluded so telemetry refreshes do
    # not force retraining.
    topology = sorted(
        (str(u), str(v), str(a.get("mode", "")), round(float(a.get("distance_km") or 0.0), 1))
        for u, v, a in edges
    )
    digest = hashlib.sha256(repr((node_ids, topology)).encode("utf-8")).hexdigest()[:16]
    cache_key = (digest, seed)
    if cache_key in _GNN_CACHE:
        return _GNN_CACHE[cache_key]

    device = _resolve_gnn_device()
    torch.manual_seed(seed)
    model = CorridorPropagationGNN().to(device)
    optimizer = torch.optim.Adam(model.parameters(), lr=0.025)

    ports = [
        nid
        for nid in node_ids
        if registry.validate_id(nid) and registry.get(nid).entity_type == EntityType.PORT
    ]
    sample_pool = ports or node_ids[:6]
    rng = random.Random(seed)

    # Prebuild 10 diverse cascade snapshots supervised by Tier-2 BPR physics
    snapshots = []
    for i in range(10):
        target = sample_pool[i % len(sample_pool)]
        sev = 0.35 + 0.55 * rng.random()
        t2_nodes, t2_edge_mults, t2_delays, _, _, _ = propagate_graph_context_tier2(
            graph_store=graph_store,
            registry=registry,
            affected_nodes=[target],
            severity=sev,
            k_hops=3,
            base_node_multipliers={target: max(0.05, 1.0 - sev)},
            base_edge_multipliers={},
        )
        # Train on the same edge features inference sees: post-Tier-2 edge multipliers, not all-ones.
        _, nx_t, es_t, ed_t, ea_t = _build_graph_tensors(
            graph_store, registry, {target}, sev, t2_edge_mults, device
        )
        target_delays = torch.tensor(
            [float(t2_delays.get(nid, 0.0)) for nid in node_ids],
            dtype=torch.float32,
            device=device,
        )
        target_attens = torch.tensor(
            [max(0.0, 1.0 - float(t2_nodes.get(nid, 1.0))) if nid != target else 0.0 for nid in node_ids],
            dtype=torch.float32,
            device=device,
        )
        snapshots.append((nx_t, es_t, ed_t, ea_t, target_delays, target_attens))

    model.train()
    for _epoch in range(35):
        total_loss = torch.tensor(0.0, device=device)
        for nx_t, es_t, ed_t, ea_t, y_del, y_att in snapshots:
            p_del, p_att = model(nx_t, es_t, ed_t, ea_t)
            loss = nn.functional.smooth_l1_loss(p_del, y_del) + 4.0 * nn.functional.mse_loss(p_att, y_att)
            total_loss = total_loss + loss
        optimizer.zero_grad()
        (total_loss / float(max(1, len(snapshots)))).backward()
        optimizer.step()

    model.eval()
    _GNN_CACHE[cache_key] = model
    return model


def propagate_graph_context_tier3_gnn(
    graph_store: CorridorGraphStore,
    registry: CanonicalEntityRegistry,
    affected_nodes: list[str],
    severity: float,
    k_hops: int,
    base_node_multipliers: dict[str, float],
    base_edge_multipliers: dict[str, float],
    decay_gamma: float = 0.45,
    seed: int = 42,
) -> tuple[dict[str, float], dict[str, float], dict[str, float], list[str], dict[str, float], dict[str, float]]:
    """
    Execute Tier-3 PyTorch GNN cascade prediction blended with Tier-2 BPR edge loads.
    Strictly preserves non-negative delays and [0.05, 1.0] capacity multiplier bounds.
    """
    t2_nodes, t2_edges, t2_delays, impacted_nodes, loads_teu, ratios = propagate_graph_context_tier2(
        graph_store=graph_store,
        registry=registry,
        affected_nodes=affected_nodes,
        severity=severity,
        k_hops=k_hops,
        base_node_multipliers=base_node_multipliers,
        base_edge_multipliers=base_edge_multipliers,
        decay_gamma=decay_gamma,
    )
    if not HAS_TORCH:
        return t2_nodes, t2_edges, t2_delays, impacted_nodes, loads_teu, ratios

    model = _get_or_train_gnn_for_graph(graph_store, registry, seed=seed)
    device = next(model.parameters()).device
    affected_set = set(affected_nodes)
    node_ids, nx_t, es_t, ed_t, ea_t = _build_graph_tensors(
        graph_store, registry, affected_set, severity, t2_edges, str(device)
    )

    with torch.no_grad():
        pred_delays, pred_attens = model(nx_t, es_t, ed_t, ea_t)
        p_del_list = pred_delays.detach().cpu().tolist()
        p_att_list = pred_attens.detach().cpu().tolist()

    impacted_set = set(impacted_nodes)
    node_mults = dict(t2_nodes)
    delays_hrs = dict(t2_delays)
    for nid, d_gnn, a_gnn in zip(node_ids, p_del_list, p_att_list, strict=True):
        if nid not in impacted_set:
            continue
        blended_delay = max(0.0, 0.55 * float(d_gnn) + 0.45 * float(t2_delays.get(nid, 0.0)))
        if blended_delay > 0.05:
            delays_hrs[nid] = round(blended_delay, 2)
        if nid not in affected_set:
            base_m = float(base_node_multipliers.get(nid, 1.0))
            gnn_m = max(0.30, 1.0 - float(a_gnn))
            t2_m = float(t2_nodes.get(nid, 1.0))
            node_mults[nid] = round(max(0.05, min(base_m, 0.55 * gnn_m + 0.45 * t2_m)), 4)

    return node_mults, t2_edges, delays_hrs, impacted_nodes, loads_teu, ratios


class Tier3GNNPropagationSimulator:
    """
    Standalone Operator implementing Tier-3 PyTorch Message-Passing GNN propagation.
    """

    def __init__(
        self,
        graph_store: CorridorGraphStore | None = None,
        registry: CanonicalEntityRegistry | None = None,
        decay_gamma: float = 0.45,
    ) -> None:
        self.registry = registry or get_canonical_registry()
        self.graph_store = graph_store or CorridorGraphStore.load_from_json(registry=self.registry)
        self.decay_gamma = decay_gamma

    def run(
        self,
        state: PipelineState,
        cfg: PipelineConfig,
        rng: random.Random,
    ) -> tuple[PipelineState, OperatorResult]:
        _ = rng
        t0 = time.perf_counter()

        event = state.event
        ctx = state.graph_context
        if not event or not ctx:
            err = "PROPAGATE requires prior event and GraphContext from GRAPH_ANALYZE."
            return state, OperatorResult(
                operator_type=OperatorType.PROPAGATE,
                success=False,
                message=err,
                error=err,
            )

        affected_nodes = [event.primary_entity_id] + [
            nid for nid in event.affected_entity_ids if nid != event.primary_entity_id
        ]
        node_mults, edge_mults, delays_hrs, impacted_nodes, loads_teu, ratios = (
            propagate_graph_context_tier3_gnn(
                graph_store=self.graph_store,
                registry=self.registry,
                affected_nodes=affected_nodes,
                severity=event.severity,
                k_hops=ctx.k_hops,
                base_node_multipliers=ctx.node_capacity_multipliers,
                base_edge_multipliers=ctx.edge_capacity_multipliers,
                decay_gamma=self.decay_gamma,
                seed=cfg.random_seed,
            )
        )

        updated_ctx = ctx.model_copy(
            update={
                "impacted_nodes": impacted_nodes,
                "node_capacity_multipliers": node_mults,
                "edge_capacity_multipliers": edge_mults,
                "propagated_node_delays_hrs": delays_hrs,
                "hop_decay_applied": True,
                "propagation_tier": 3,
                "redistributed_edge_loads_teu": loads_teu,
                "edge_congestion_ratios": ratios,
            }
        )

        duration_ms = (time.perf_counter() - t0) * 1000.0
        op_cost = 0.0025
        trace_item = OperatorTraceItem(
            step_index=state.step_count + 1,
            operator_type=OperatorType.PROPAGATE,
            input_summary=f"Tier-3 PyTorch GNN propagation from {event.primary_entity_id} (k={ctx.k_hops})",
            output_summary=(
                f"GNN inferred cascade across {len(delays_hrs)} nodes and {len(loads_teu)} active links"
            ),
            metrics={"propagation_tier": 3, "gnn_nodes": len(delays_hrs)},
            duration_ms=round(duration_ms, 2),
            cost=op_cost,
            seed=cfg.random_seed,
            timestamp=datetime.now(UTC),
        )
        new_state = state.transition(updates={"graph_context": updated_ctx}, trace_item=trace_item)
        return new_state, OperatorResult(
            operator_type=OperatorType.PROPAGATE,
            success=True,
            message=f"Tier-3 GNN PROPAGATE updated {len(delays_hrs)} corridor nodes.",
            duration_ms=round(duration_ms, 2),
            cost=op_cost,
            artifacts={
                "propagated_nodes": len(delays_hrs),
                "redistributed_links": len(loads_teu),
                "propagation_tier": 3,
            },
        )
