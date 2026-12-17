# Novelty & Research-Grade Enhancements — ASCI Control Tower

This document details the three novel capabilities added to the **Adaptive Supply Chain Risk Intelligence (ASCI)** platform (`v2_india` National India Automotive Logistics Network), extending the Stage A–E pipeline with **zero new external dependencies** while directly advancing **SDG 9 (Industry, Innovation & Infrastructure)** and **SDG 13 (Climate Action)**.

---

## Architecture Overview

```mermaid
flowchart LR
    A["Stage A: Live Feeds\n& Trust Tiers"] --> B["Stage B: 3-Tier\nGNN Propagation"]
    B --> C["Stage C: FAISS RAG\n& Calibrated Policy"]
    C --> D["Stage D: Multi-Commodity\nOR-Tools + HiGHS LP"]
    D --> E["Stage E: Control Tower\n& DeBERTa-v3 NLI"]

    N1["1. Speed–Cost–Carbon\nPareto Frontier Optimizer"] -.-> D
    N2["2. DeBERTa-v3 NLI-Verified\n'Ask ASCI' Corridor Copilot"] -.-> C
    N2 -.-> E
    N3["3. N-1 Pre-Mortem\nSPOF Vulnerability Heatmap"] -.-> D
    N3 -.-> E
```

---

## 1. Speed vs. Cost vs. Carbon (CO₂e) Multi-Objective Pareto Frontier Optimizer

### Motivation & Novelty
Standard supply-chain network optimizers minimize a single scalar objective (freight cost). On India's national automotive logistics network (`v2_india`), electrified intermodal rail is cheaper and cleaner than highway trucking (`$216.4/TEU` vs. `$244.9/TEU`), whereas road is **40% faster** (`13.3 h` average transit vs. `22.1 h` rail). Operators therefore face a real-world three-way trade-off between **transit speed (line-stop prevention)**, **daily freight cost**, and **greenhouse gas emissions (CO₂e)**.

### Technical Implementation
- **Emission Factor Calibration** (`src/asci/stages/stage_d_optimiser.py`):
  - Uses published **GLEC Framework v3.0 & Indian Railways Electrified Freight** factors at `14.0 tonnes/TEU` average payload:
    - Road freight: `0.062 kg CO₂e / tonne-km` (`0.868 kg CO₂e / TEU-km`)
    - Electrified intermodal rail: `0.018 kg CO₂e / tonne-km` (`0.252 kg CO₂e / TEU-km`, ~71% lower emissions per TEU-km)
- **Multi-Objective LP Formulation** (`_build_lp_instance` & `compute_pareto_frontier`):
  - Extends each edge's LP objective coefficient with optional speed-urgency (`speed_penalty_usd_per_hr`) and shadow carbon price (`carbon_price_usd_per_tonne`) terms while preserving exact pure-freight cost and dual-solver parity when both are `0.0`.
  - Sweeps **6 distinct operating policies** through Google OR-Tools GLOP:
    1. **Express Road** (minimum lead time — `11.1 h` avg transit, `35.1%` rail, `~$246.2k/d`, `303.3 t CO₂e/d`)
    2. **Urgent Transit**
    3. **Fast Multimodal**
    4. **Speed-Balanced** (`11.6 h` avg transit, `40.7%` rail, `~$238.4k/d`, `281.3 t CO₂e/d`)
    5. **Lowest Cost** (`11.9 h` avg transit, `42.5%` rail, `~$235.2k/d`, `270.4 t CO₂e/d`)
    6. **Max Green Rail** (`$500/t` shadow carbon price — `269.5 t CO₂e/d`, avoiding **~455.6 t CO₂e/day** / **~166,300 t CO₂e/year** vs. an all-road benchmark)
- **REST Endpoint**: `POST /optimize/pareto` (`src/asci/api/main.py`)
- **Frontend UI** (`frontend/src/components/ParetoFrontierPanel.tsx`, wired into `OptimizationView.tsx`):
  - Interactive 6-stop Operating Policy slider + clickable policy cards.
  - Auto-scaled SVG Cost-vs-CO₂e Pareto curve with gradient fill, dashed axis crosshairs, and smart non-clipping active labels.
  - Live KPI cards for **Daily Freight Cost**, **Daily CO₂e Emissions**, **Intermodal Rail Share**, **Avg Transit Time**, and **Annualized Rail Decarbonization**.

---

## 2. DeBERTa-v3 NLI-Verified "Ask ASCI" Corridor Copilot

### Motivation & Novelty
Conventional RAG chatbots bolted onto operational dashboards frequently hallucinate quantities or extrapolate unverified risk claims. ASCI introduces a **claim-level NLI-verified operational copilot** that grounds every answer in live SQLite, OR-Tools, PortWatch, and FAISS state, then independently audits **every single generated sentence** using `cross-encoder/nli-deberta-v3-small`.

### Technical Implementation
- **Grounded Context & Prompt Isolation** (`src/asci/llm/copilot.py` — `GroundedCorridorCopilot`):
  - Queries live active disruptions (`SQLiteEventStore`), latest verified mitigation plan (`DecisionTraceStore` / session cache), PortWatch AIS anomalies, OEM plant inventory cover (`days_of_cover`), and top-5 semantic snippets from persistent `FAISS` (`BAAI/bge-small-en-v1.5`).
  - Wraps user queries and third-party snippets inside `<UNTRUSTED_USER_QUESTION>` and `<UNTRUSTED_EVIDENCE>` boundaries to neutralize prompt-injection attacks.
  - Generates concise 2–3 sentence responses via Groq (`openai/gpt-oss-20b`), with a deterministic grounded fallback when offline.
- **Two-Stage Grounding Verification**:
  1. **Citation Gate (`verify_briefing_citations`)**: Strips any `[CIT_...]` tag not present in the retrieved evidence set (blocking fabricated citations such as `CIT_FAKE_HACK_999`).
  2. **Sentence-Level DeBERTa-v3 NLI (`NLIEntailmentVerifier.verify_claims`)**: Reuses the already-loaded `cross-encoder/nli-deberta-v3-small` model in memory to label every sentence `ENTAILED`, `NEUTRAL`, or `CONTRADICTED` with exact probability scores and an overall `grounded_ratio`.
- **REST Endpoint**: `POST /copilot/ask` (`src/asci/api/main.py`)
- **Frontend UI** (`frontend/src/components/layout/CopilotDrawer.tsx`, triggered from `TopNavbar.tsx` & `App.tsx`):
  - Accessible from any tab via the **"Ask ASCI"** button.
  - Provides quick-ask operational prompt chips, per-sentence color-coded **ENTAILED / NEUTRAL / CONTRADICTED** NLI badges, and expandable FAISS evidence cards.

---

## 3. N-1 Pre-Mortem Vulnerability & Single-Point-of-Failure (SPOF) Heatmap

### Motivation & Novelty
Most disruption dashboards are purely reactive—they compute rerouting only *after* a cyclone, strike, or outage hits. ASCI adds a **proactive N-1 Pre-Mortem Contingency Engine** that stress-tests every gateway port and inland container depot (ICD) in advance using the exact multi-commodity OR-Tools GLOP solver to expose hidden structural single points of failure before disasters occur.

### Technical Implementation
- **N-1 Contingency Sweep Engine** (`src/asci/stages/vulnerability.py` — `run_n1_vulnerability_sweep`):
  - Computes the unperturbed baseline LP cost and demand fulfillment across the full network.
  - Sequentially simulates a standardized **85% capacity loss / 4-day outage** at each of the **31 facilities** (16 Ports + 15 ICDs) in `~206 ms` total.
  - Quantifies per facility:
    - `cost_surge_usd` & `cost_surge_pct` (additional daily rerouting cost if lost)
    - `unmet_teu_exposure` (unrecoverable plant demand shortfall)
    - `baseline_flow_teu` (normal daily throughput dependency)
    - `most_exposed_plant_name` & `min_ttls_days` (which OEM factory is impacted first)
    - Normalized `criticality_score` (`0–100`), `resilience_score` (`100 - criticality`), and `spof_tier` (`CRITICAL`, `HIGH`, `MODERATE`, `RESILIENT`).
  - Produces a network-wide **Network Resilience Index** (`92.5 / 100` on `v2_india`, flagging `PORT_HAZIRA` as the #1 Critical SPOF at `98.2/100` criticality with `+$2,209/day` rerouting cost surge).
- **REST Endpoint**: `GET /network/vulnerability` (`src/asci/api/main.py`, cached per `(shock_severity, duration_days)` with optional `refresh=true`).
- **Frontend UI** (`frontend/src/components/CorridorMap.tsx` & `NetworkView.tsx`):
  - **"Run N-1 Pre-Mortem SPOF Heatmap"** toggle button in the Network tab.
  - Colors all 31 Ports & ICDs on the Leaflet India GIS map by structural SPOF tier (crimson `CRITICAL`, amber `HIGH`, sky `MODERATE`, emerald `RESILIENT`) with enriched tooltips.
  - Displays a ranked **Top-10 Single Points of Failure** table where clicking any row focuses and inspects that facility directly.

---

## Summary of Modified & Added Files

| Layer | File | Purpose |
|---|---|---|
| Backend (Stage D) | `src/asci/stages/stage_d_optimiser.py` | GLEC/Indian Railways CO₂e factors, speed-urgency & carbon-price LP terms, `compute_pareto_frontier()` |
| Backend (LLM/NLI) | `src/asci/llm/copilot.py` *(new)* | `GroundedCorridorCopilot` with FAISS retrieval, prompt isolation, and DeBERTa-v3 NLI claim audit |
| Backend (Stage B/D) | `src/asci/stages/vulnerability.py` *(new)* | `run_n1_vulnerability_sweep()` N-1 Pre-Mortem SPOF analyzer |
| Backend (API) | `src/asci/api/main.py` | Added `POST /optimize/pareto`, `POST /copilot/ask`, and `GET /network/vulnerability` |
| Frontend (UI) | `frontend/src/components/ParetoFrontierPanel.tsx` *(new)* | Interactive auto-scaled Speed–Cost–Carbon Pareto chart, slider, KPIs & comparison table |
| Frontend (UI) | `frontend/src/components/layout/CopilotDrawer.tsx` *(new)* | Slide-over "Ask ASCI" drawer with per-sentence DeBERTa-v3 NLI badges & FAISS evidence |
| Frontend (UI) | `frontend/src/components/OptimizationView.tsx` | Added **"Cost vs. Carbon Pareto"** sub-tab |
| Frontend (UI) | `frontend/src/components/NetworkView.tsx` & `CorridorMap.tsx` | Added **"Run N-1 Pre-Mortem SPOF Heatmap"** toggle, map overlay & Top-10 SPOF table |
| Frontend (Nav/API) | `TopNavbar.tsx`, `App.tsx`, `client.ts`, `asci.ts`, `vite.config.ts` | Added "Ask ASCI" navbar button, TypeScript contracts, API client methods, and Vite dev proxies |
| Tests | `tests/test_novel_features.py` *(new)* | Integration tests for Pareto monotonicity, Copilot NLI & prompt-injection immunity, and N-1 SPOF sweep |

---

## Verification Summary
- **Backend Automated Tests**: `239 passed, 0 failed` (`pytest tests/ -q`, including all 3 new integration tests in `tests/test_novel_features.py`).
- **Frontend Build**: `tsc -b && vite build` passed with `0` errors.
- **Live `v2_india` Smoke Test**:
  - `POST /optimize/pareto`: 6 multi-commodity CVaR LPs solved in `~47 ms`.
  - `POST /copilot/ask`: Verified live Groq (`openai/gpt-oss-20b`) + DeBERTa-v3 NLI (`nli:cross-encoder/nli-deberta-v3-small`) claim scoring & prompt-injection blocking.
  - `GET /network/vulnerability`: 31 facilities (16 Ports + 15 ICDs) swept in `~206 ms`.
