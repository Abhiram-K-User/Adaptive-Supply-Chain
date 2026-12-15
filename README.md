# Adaptive Supply Chain Intelligence Platform (ASCI)
## Integrated Agentic-RAG & Mathematical Optimization Control Tower (v2.0 / v3.0 National)
### India Port-Hinterland Automotive Logistics Network

[![Python 3.11+](https://img.shields.io/badge/python-3.11%20%7C%203.12%20%7C%203.13-blue.svg)](https://www.python.org/downloads/)
[![Pydantic v2](https://img.shields.io/badge/pydantic-v2.10+-green.svg)](https://docs.pydantic.dev/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.110+-009688.svg)](https://fastapi.tiangolo.com)
[![Google OR-Tools](https://img.shields.io/badge/OR--Tools-GLOP%20LP-4285F4.svg)](https://developers.google.com/optimization)
[![SciPy HiGHS](https://img.shields.io/badge/SciPy-HiGHS%20Dual--Solver-8CAAE6.svg)](https://scipy.org)
[![React 18](https://img.shields.io/badge/frontend-React%2018%20%2B%20Vite%20%2B%20Tailwind-61DAFB.svg)](https://react.dev/)

The **Adaptive Supply Chain Intelligence Platform (ASCI)** converts live multimodal disruption signals (GDACS cyclones/floods, GDELT/Indian RSS news, Open-Meteo node weather, IMF PortWatch AIS vessel drops) into mathematically verified, citation-grounded mitigation plans across India's national automotive logistics network (`v2_india`: `46` entities, `173` links) and South India benchmark corridors (`v0_core` / `v1_corridor`).

---

## 1. Master Plans & Documentation Directory

The project follows a structured engineering hierarchy:

| Document | Role | Path |
| :--- | :--- | :--- |
| **Master Plan (PRD)** | Governing 9-Phase Product Contract & Formal Invariants | [`adaptive_supply_chain_intelligence_prd.md`](adaptive_supply_chain_intelligence_prd.md) |
| **Current Implementation Plan** | Prototype Demo Priorities & Placeholder Elimination | [`DEMO_NEXT_STEPS.md`](DEMO_NEXT_STEPS.md) |
| **Setup & Onboarding Guide** | Step-by-step installation, environment & build guide | [`docs/SETUP.md`](docs/SETUP.md) |
| **Architecture Specification** | 5-stage pipeline, LP dual-solver, & design tokens | [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) |
| **REST API Reference** | Complete endpoint documentation, schemas & payloads | [`docs/API_REFERENCE.md`](docs/API_REFERENCE.md) |
| **Technical Context & Invariants** | Immutable state rules, USKL store contracts & history | [`docs/PROJECT_CONTEXT.md`](docs/PROJECT_CONTEXT.md) |
| **Milestone Roadmap** | PRD Gate G0–G5 status & immediate demo tasks | [`docs/ROADMAP.md`](docs/ROADMAP.md) |

---

## 2. Repository Structure

The repository is organized into distinct, clean modules:

```
Adaptive-Supply-Chain/
├── backend/                       # Python ASGI server entrypoint
│   ├── __init__.py
│   └── app/
│       ├── __init__.py
│       └── main.py                # FastAPI instance forwarding to asci.api.main
├── data/                          # USKL seed corpora and geo feeds
│   ├── feeds/                     # Sample and replay disruption feeds (GDACS, GDELT, RSS)
│   └── seeds/                     # Corridor topology definitions (v0_core, v1_corridor)
├── docs/                          # Comprehensive system documentation
│   ├── SETUP.md                   # Developer setup & onboarding instructions
│   ├── ARCHITECTURE.md            # 5-stage pipeline, LP dual-solver, & design tokens
│   ├── API_REFERENCE.md           # REST API endpoints & schemas
│   ├── PROJECT_CONTEXT.md         # Full technical invariants & data store specifications
│   └── ROADMAP.md                 # Master PRD milestones & current demo tasks
├── frontend/                      # React 18 + TypeScript + Vite + Tailwind CSS SPA
│   ├── dist/                      # Production build assets (served by backend)
│   ├── src/                       # React components, pages, contexts, & API client
│   ├── package.json
│   ├── tailwind.config.ts
│   └── vite.config.ts             # Vite dev server with proxy to :8000
├── scripts/                       # Operational and benchmarking scripts
│   ├── run_demo.py                # Single-command demonstration runner
│   └── run_suite_s1.py            # Statistical benchmark suite (Gate G2 validation)
├── src/asci/                      # Core ASCI Python package
│   ├── api/                       # FastAPI REST endpoints & static file mounting
│   ├── benchmarks/                # Suite S1–S4 benchmarking modules
│   ├── core/                      # Immutable PipelineState, contracts, canonical registry
│   ├── ingestion/                 # Multimodal adapters (GDACS, GDELT, Weather, PortWatch)
│   ├── llm/                       # Multi-provider LLM client & RAG briefing generator
│   ├── stages/                    # 5-Stage optimization pipeline (Stage A -> Stage E)
│   └── uskl/                      # Unified Supply Chain Knowledge Layer stores
├── tests/                         # Pytest test suite (116+ unit & integration tests)
├── adaptive_supply_chain_intelligence_prd.md # MASTER PLAN (Product Requirements Document)
├── DEMO_NEXT_STEPS.md             # CURRENT IMPLEMENTATION PLAN (Prototype Roadmap)
├── Dockerfile                     # Multi-stage container specification
├── pyproject.toml                 # Python package metadata & dependencies
├── requirements.txt               # Pinned Python requirements
└── README.md                      # Repository landing page
```

---

## 3. Hardware Requirements, Dependencies & Quick Start

### 3.1. Hardware & System Requirements

| Tier | CPU / GPU | RAM | Disk Space | Notes |
| :--- | :--- | :--- | :--- | :--- |
| **Minimum (CPU)** | 4-core x64 CPU | 8 GB RAM | ~1.5 GB free | Runs full OR-Tools/HiGHS LP, FAISS CPU, and HuggingFace models on CPU |
| **Recommended (GPU)** | 8-core CPU + NVIDIA GPU (`>= 4 GB VRAM`, CUDA 12.1) | 16 GB RAM | ~3 GB free | Accelerates `BAAI/bge-small-en-v1.5` & Cross-Encoder inference automatically when `torch.cuda.is_available()` |

* **Software**: Python `3.11+`, Node.js `18+` & npm, Git (plus Docker Desktop optional for containerized Gate G5 builds).
* **Cached Model Weights (first run)**: ~790 MB downloaded once to `~/.cache/huggingface/hub/` (`BAAI/bge-small-en-v1.5` ~130 MB + `cross-encoder/ms-marco-MiniLM-L-6-v2` ~90 MB + `cross-encoder/nli-deberta-v3-small` ~568 MB). Set `ASCI_OFFLINE=1` to force zero-download deterministic fallback mode.

### 3.2. Installation Steps

```bash
# 1. Create & activate Python virtual environment
python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
# Linux / macOS:
# source .venv/bin/activate

# 2. Install core backend & OR-Tools/HiGHS optimization dependencies
pip install -e .

# 3. Install Neural Semantic RAG & FAISS stack (bi-encoder, cross-encoder, FAISS, fuzzy matching)
pip install faiss-cpu sentence-transformers rapidfuzz
# Optional NVIDIA CUDA PyTorch wheel (if torch CPU-only was installed and you have an NVIDIA GPU):
# pip install --upgrade torch --index-url https://download.pytorch.org/whl/cu121

# 4. Environment configuration
cp .env.example .env
# Edit .env and set:
#   ASCI_NETWORK_SCALE=v2_india
#   GROQ_API_KEY=<your-groq-key>          # or GEMINI_API_KEY / OPENAI_API_KEY
# Optional overrides:
#   ASCI_VECTOR_ENCODER=auto              # auto | neural | hashed
#   ASCI_NEURAL_GRADER=1                  # 1 = ms-marco Cross-Encoder, 0 = heuristic
#   ASCI_NLI_ENABLED=1                    # 1 = DeBERTa-v3 claim-level NLI gate, 0 = lexical fallback
#   TOMTOM_API_KEY=                       # (Optional) TomTom Traffic Flow v4 live congestion key
#   ASCI_DIESEL_SURCHARGE_PCT=0.0         # (Optional) freight fuel surcharge percentage [-20..50]
#   ASCI_OFFLINE=0                        # 1 disables HuggingFace model loading completely

# 5. Build React + TypeScript frontend bundle
cd frontend
npm install
npm run build
cd ..
```

### 3.3. Run the Control Tower

```powershell
# PowerShell (serves REST API, persisted vector/SQLite stores, and built React UI on port 8000)
$env:PYTHONPATH = "src"
python scripts/run_demo.py --scale v2_india --data-dir ./local_data
```

```bash
# Cross-platform ASGI server option
python -m uvicorn backend.app.main:app --host 0.0.0.0 --port 8000 --reload
```

- **Operational Control Tower UI**: [http://127.0.0.1:8000/](http://127.0.0.1:8000/)
- **Interactive Swagger API Documentation**: [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)
- **Live Neural/LLM Readiness Check**: [http://127.0.0.1:8000/health](http://127.0.0.1:8000/health) and [http://127.0.0.1:8000/llm/status](http://127.0.0.1:8000/llm/status)

For UI development with instantaneous Hot Module Reloading (HMR):
```bash
# In frontend directory:
npm run dev
# Open http://localhost:5173/ (proxies API requests to http://127.0.0.1:8000)
```

---

## 4. Key Architectural Highlights

### 4.1. 5-Stage Agentic Pipeline
1. **Stage A (Perception)**: Multimodal ingestion (GDACS, GDELT/RSS, Open-Meteo Weather, IMF PortWatch) + live market/corridor telemetry (ECB Frankfurter USD/INR FX, weather-coupled road speeds, optional TomTom traffic) with `<UNTRUSTED_DOCUMENT>` prompt injection boundaries.
2. **Stage B (Corridor Risk)**: Tier-1 BFS, Tier-2 BPR dynamic congestion propagation, and **Tier-3 Pure-PyTorch edge-conditioned Message-Passing GNN** (`CorridorPropagationGNN`), with Time-to-Line-Stop (TTLS) plant forecasts.
3. **Stage C (Neural Agentic RAG Controller)**: Persistent FAISS vector store (`BAAI/bge-small-en-v1.5`), Cross-Encoder evidence grading (`ms-marco-MiniLM-L-6-v2`), Groq prompt-isolated query reformulation (`REWRITE_QUERY`), PortWatch weekly-seasonal Holt-Winters conformal forecasting + empirical recovery curves, **15-scenario Monte Carlo CVaR sampling** (`5–30` configurable draws), and **temperature-calibrated** PyTorch `MaskedMLPPolicy`.
4. **Stage D (Dual-Solver LP Optimizer)**: Multi-commodity flow allocation (`CVaR` over empirical Monte Carlo scenarios) via **Google OR-Tools GLOP** primary LP solver independently verified by **SciPy HiGHS** dual-solver ($< 0.1\%$ gap) + L1–L3 verifiers.
5. **Stage E (Control Tower)**: Interactive conformal prediction charts (`ConformalForecastChart`), Tier-3 GNN & Monte Carlo sandbox controls, Cytoscape network graph, Leaflet geospatial visualization, and citation- + NLI-entailment-verified (`nli-deberta-v3-small`) Groq executive briefing.

### 4.2. Warm Editorial Control Tower UI
- **Paper-Light Editorial Palette**: Grounded `#f3f0e8` / `#fbfaf6` paper cards (`#e4dfd3` borders) paired with olive (`#56661a`) and lime (`#d4ee5e`) interactive accents and `Instrument Serif` / `DM Sans` / `JetBrains Mono` typography.
- **Interactive Telemetry & Model Controls**: Top navbar FX/capability telemetry bar, `ConformalForecastChart` (observed calls + dashed Holt-Winters forecast + shaded 90% split-conformal bands), Tier 1–3 propagation selector, Monte Carlo scenario draw slider, and Workstream 1–4 execution trace metric badges.
- **Iconography**: 100% strict adherence to Lucide React SVG vectors (zero emojis).

---

## 5. Testing & Verification

```bash
# Run complete test suite (unit + integration)
pytest tests/ -v

# Run Gate G2 Suite S1 statistical benchmark
python scripts/run_suite_s1.py
```

See [`docs/SETUP.md`](docs/SETUP.md) for full developer onboarding instructions.
