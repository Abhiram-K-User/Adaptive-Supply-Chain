"""
Operator protocol, execution contracts, and configuration schemas.
Enforces the immutable boundary:
run(state: PipelineState, cfg: PipelineConfig, rng: random.Random) -> tuple[PipelineState, OperatorResult]
"""

from __future__ import annotations

import random
from pathlib import Path
from typing import Any, Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field

from asci.core.state import OperatorType, PipelineState


class PipelineConfig(BaseModel):
    """Execution parameters and computational budget configuration."""

    model_config = ConfigDict(frozen=True)

    lambda_cost_budget: float = Field(
        default=0.05,
        ge=0.0,
        description="Cost penalty lambda balancing search cost against regret",
    )
    max_steps: int = Field(default=12, ge=1, le=50, description="Hard step limit per Section 6.3")
    random_seed: int = Field(default=42, description="Deterministic seed for reproducibility")
    solver_type: str = Field(default="OR_TOOLS", description="Primary solver engine")
    risk_mode: Literal["DETERMINISTIC", "EXPECTED_COST", "CVAR"] = Field(
        default="EXPECTED_COST",
        description="Optimization risk mode across scenario_set",
    )
    cvar_alpha: float = Field(
        default=0.90,
        ge=0.5,
        lt=1.0,
        description="Tail confidence quantile alpha for CVaR risk-aware planning",
    )
    cvar_weight: float = Field(
        default=0.50,
        ge=0.0,
        le=1.0,
        description="Convex combination weight on CVaR tail risk vs expected cost",
    )
    enable_multi_commodity: bool = Field(
        default=True,
        description="Disaggregate automotive cargo across component sub-commodities",
    )
    enable_propagation: bool = Field(
        default=True,
        description="Enable cascading spillover propagation in Stage B",
    )
    enable_llm: bool = Field(
        default=False,
        description="Enable optional live LLM extraction and Stage E briefing synthesis (falls back deterministically offline)",
    )
    llm_provider: Literal["auto", "groq", "gemini", "openai", "ollama", "deterministic"] | None = Field(
        default=None,
        description="Optional runtime LLM provider override",
    )
    propagation_tier: Literal[1, 2, 3] = Field(
        default=2,
        description="Propagation model tier: 1=BFS hop-decay, 2=dynamic BPR load redistribution, 3=PyTorch GNN cascade",
    )
    evidence_time_cutoff: bool = Field(
        default=True,
        description=(
            "Only retrieve evidence published on or before the event date. Prevents hindsight leakage "
            "(e.g. post-event analyses) when replaying historical disruptions."
        ),
    )
    scenario_sampling_mode: Literal["discrete_3", "monte_carlo"] = Field(
        default="discrete_3",
        description="Scenario generation strategy: discrete_3 (classic) or monte_carlo (empirical bootstrap CVaR)",
    )
    scenario_count: int = Field(
        default=15,
        ge=3,
        le=50,
        description="Number of scenarios sampled when scenario_sampling_mode='monte_carlo'",
    )
    network_scale: Literal["v0_core", "v1_corridor", "v2_india"] = Field(
        default="v0_core",
        description=(
            "Seed topology: v0_core / v1_corridor are the synthetic South India benchmark graphs; "
            "v2_india is the national network built from public data (scripts/build_india_network.py)"
        ),
    )
    line_stop_penalty_per_day: float = Field(
        default=25000.0,
        ge=0.0,
        description="Daily penalty weight for plant assembly delay exceeding days-of-cover",
    )
    evidence_trust_threshold: float = Field(default=0.5, ge=0.0, le=1.0)
    k_hop_neighborhood: int = Field(default=2, ge=1, le=5)
    max_unmet_demand_ratio: float = Field(default=0.05, ge=0.0, le=1.0)
    controller_mode: Literal["rule_router", "learned_mlp", "always_full", "fixed_rag", "no_rag", "llm_planner"] = Field(
        default="rule_router",
        description="Stage C Agentic-RAG controller policy mode (Gate G1 rule_router or Gate G4 learned_mlp)",
    )
    policy_checkpoint_path: Path | None = Field(
        default=None,
        description="Optional saved PyTorch checkpoint path for MaskedMLPPolicy when controller_mode='learned_mlp'",
    )
    llm_planner_cache_dir: Path = Path("local_data/llm_planner_cache")
    llm_planner_allow_live: bool = False
    line_stop_margin_days: float = Field(
        default=1.5,
        ge=0.0,
        description="L3 flag when a plant time-to-line-stop falls below this buffer",
    )
    max_plan_churn_ratio: float = Field(
        default=2.0,
        ge=0.0,
        description="L3 plan-churn cap as a multiple of active edge flow when no absolute cap is set",
    )
    max_plan_churn_teu: float | None = Field(
        default=None,
        ge=0.0,
        description="Absolute L3 cap on sum |x_new - x_active|. Overrides max_plan_churn_ratio when set",
    )
    seed_registry_path: Path | None = None
    seed_graph_path: Path | None = None


class OperatorResult(BaseModel):
    """Standardized output structure for every pipeline operator."""

    model_config = ConfigDict(frozen=True)

    operator_type: OperatorType
    success: bool
    message: str
    duration_ms: float = Field(default=0.0, ge=0.0)
    cost: float = Field(default=0.0, ge=0.0)
    artifacts: dict[str, Any] = Field(default_factory=dict)
    error: str | None = None


class Operator(Protocol):
    """
    Formal operator protocol governing all stage operators and tools.
    Every operator must follow this signature without modifying state in-place.
    """

    def run(
        self,
        state: PipelineState,
        cfg: PipelineConfig,
        rng: random.Random,
    ) -> tuple[PipelineState, OperatorResult]:
        """
        Execute operator deterministically.
        Returns a new immutable PipelineState instance and an OperatorResult.
        """
        ...

