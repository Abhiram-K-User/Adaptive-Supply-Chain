# ASCI: Project Guide, Demo Flow and Change Log

*ASCI (Adaptive Supply Chain Intelligence) — the control tower for India's automotive logistics network.*

This guide explains what the project does, how each part works, how to check every feature in the UI,
how to run the demo, and everything that changed in the December 2026 improvement round.
For what is live vs assumed, see [DATA_PROVENANCE.md](DATA_PROVENANCE.md).

---

## 1. What ASCI is, in one minute

Car plants in India (Maruti, Hyundai, Tata, Kia…) depend on imported parts that arrive through container
ports (Mundra, JNPA, Chennai…) and travel by road or rail, often via inland container depots (ICDs).
When a cyclone, flood, strike or port slowdown hits one of those nodes, parts stop flowing, and a plant
can halt its assembly line within days.

ASCI watches live disruption signals, works out which ports, depots and plants are affected, and computes a
**mathematically optimal rerouting plan**: which port, which route, road or rail, how many containers. It
checks that plan with two independent solvers and a three-layer verifier, and explains it in a short
briefing whose claims are fact-checked against evidence. A human then approves, edits or rejects the plan,
and that decision becomes memory for next time.

**Example:** a cyclone closes Kamarajar Port (Ennore). ASCI sees the GDACS alert and news, marks Kamarajar and
nearby nodes as disrupted, estimates how long recovery takes from real past disruptions, and shifts the
inbound parts for Hyundai and Renault-Nissan to Chennai Port, Krishnapatnam and rail via ICD Tondiarpet,
at the lowest cost that keeps every plant running.

**The network** (default `v2_india`): 16 container ports, 15 inland depots and 15 assembly plants (46 nodes),
connected by 173 road and rail links, built from public data with 21 cited sources.

---

## 2. How it works: the 5-stage pipeline

Every plan goes through stages A → E. You can watch them on **Overview → Pipeline** (the six green ticks).

| Stage | Name | What it does | Where you see it |
|---|---|---|---|
| **A** | Event perception | Reads a raw alert or news story (treated as untrusted text), works out *what* happened, *where* (matched to a real node in the registry), how severe it is and how long it lasts. Optionally uses an LLM (Groq), with a rule-based fallback. Merges duplicate reports of the same event (corroboration). | Risk → Corroborated Disruption Incidents |
| **B** | Graph risk propagation | Spreads the disruption through the network: which neighbouring nodes lose capacity, how much delay builds up, which plants risk a line-stop. Three tiers: 1 = hop-decay, 2 = congestion-based load spillover (BPR), 3 = a small graph neural network (GNN). | Overview map (orange/red nodes), Forecast → Plant time-to-line-stop |
| **C** | Agentic RAG controller | Gathers evidence before planning: searches documents, grades them, rewrites the query if the evidence is weak, pulls the port's recovery curve and past human decisions, then builds disruption **scenarios** (e.g. 15 Monte-Carlo draws of how bad and how long). A learned policy decides which steps are worth their cost. | Records → Operator Execution Audit Trace |
| **D** | Optimise and verify | Solves a minimum-cost flow problem (a linear program) over all scenarios, with **OR-Tools (GLOP)** and **SciPy HiGHS** independently, then runs the **L1–L3 verifier**. The plan passes only if both solvers agree and all checks pass. | Optimise page, Overview → L1–L3 Math Checks |
| **E** | Dashboard and briefing | Builds the map payload, plant risk table and an executive briefing. If an LLM is on, every sentence is checked against the solver's numbers and the evidence (NLI fact-check); unsupported sentences and fake citations are removed. | Overview → RAG Operational Briefing, Records → Executive Summary |

### The verifier (Stage D)

| Layer | Checks |
|---|---|
| **L1: Inputs** | Every entity exists in the registry (no hallucinated ports); the event is corroborated by sources. |
| **L2: Maths** | Every route uses real links; no link over capacity; flow is conserved at every node; OR-Tools and HiGHS objectives agree (dual-solver agreement). |
| **L3: Decision sanity** | Unmet demand within bounds; no plant below its line-stop safety margin; the plan doesn't churn too much versus the current plan; citations are grounded. |

### Learning loops

- **L1 (outcomes):** record what actually happened at a port (`POST /outcomes`) and the recovery curve updates.
- **L2 (decisions):** approvals and edits are stored and reused as precedents by Stage C.
- **L4 (playbooks):** approved plans are indexed as searchable evidence for future events.

---

## 3. Key terms

| Term | Meaning |
|---|---|
| **TEU** | Twenty-foot Equivalent Unit: one standard container. Flows are in TEU per day. |
| **ICD / CFS** | Inland Container Depot / Container Freight Station: inland rail-road hubs. |
| **Line-stop** | A plant halting production because parts ran out. *Time to line-stop* = days of stock left minus expected delay. |
| **Recovery curve** | How a port's capacity comes back day by day after a disruption (e.g. 55% → 65% → … → 100%). Now **measured** from real PortWatch history. |
| **Baseline** | A port's normal ship calls per day. Now the live mean of the last 365 days. |
| **Scenario** | One possible future (capacity cut × duration) with a probability. Plans are optimised across many. |
| **Risk modes** | *Deterministic*: plan for one expected case. *Expected cost*: average over scenarios. *CVaR*: also guards the worst 10% of scenarios (tail risk). |
| **Dual solver** | The same problem solved by two independent engines; agreement is evidence the answer is correct. |
| **RAG** | Retrieval-Augmented Generation: the system fetches real evidence before reasoning or writing. |
| **NLI fact-check** | A model that tests whether each briefing sentence is *entailed* by the evidence or solver facts. |
| **Controller modes** | How Stage C decides its steps: `rule_router` (rules), `learned_mlp` (trained policy), `always_full`, `fixed_rag`, `no_rag` (baselines for the research comparison). |
| **Disruption exposure** | (Routes page) Combined chance that at least one disruption on a route's intermediate stops bites. 0% = clear. |

---

## 4. Tour of every page, and how to check it

Top bar on every page: **Routes · Overview · Network | Forecast · Risk | Optimise · Records**, plus search (⌘K / Ctrl K),
the alerts bell, and **Run optimisation**. The thin status line under it shows backend status, network size,
USD/INR rate, the active LLM and the last feed sync. Back/forward in the browser moves between pages.

### Routes (landing page)
*Purpose:* "How do I get from this port to that plant, and what's disrupting each way?"
- Type a source and destination (or click a **Popular corridor**), then **Find routes**.
- The best route is outlined in green with a **Recommended** tag and a one-line reason.
- Each route shows distance, hours, $/TEU, mode, and a ⚠ count with exposure %. Click it to see legs and each disruption with its source.
- A red notice at the top lists disruptions **at the source or destination**: they hit every route, so they don't change the ranking.

**Check:** open `?tab=routes&from=PORT_KRISHNAPATNAM&to=PLANT_KIA_PENUKONDA`. The direct road should be recommended and routes through disrupted depots should rank below it. The URL updates after every search, so you can share it.

### Overview
*Purpose:* the one-screen status of the network and the plan in force.
- **Today / 7 days / 30 days** scopes the "new" counts.
- **Pipeline** stepper: six ticks for Intake → Brief, with a short result under each.
- **Status bar** with **Apply plan to <port>** (marks the event mitigated and records an approval).
- **KPIs:** planned daily flow, demand met, port calls (PortWatch) and **Active disruptions** (same number as the Risk badge).
- **Map:** ports (black), plants (slate), ICDs (grey); amber = restricted, coral = disrupted; blue lines = road flow, teal dashed = rail flow. Toggle **Graph** for a network view. **Fit network** reframes.
- **Mode split:** share of planned TEU by rail vs road.
- **Daily port calls:** observed calls vs the 90-day mean. Hover for values, **Table view** for numbers.
- **Bottom tabs:** Commodity Diversions (every route allocation), Plant Line-Stop Risk, RAG Operational Briefing, L1–L3 Math Checks.

**Check:** the pipeline shows six green ticks; L1–L3 Math Checks shows `DUAL_SOLVER_AGREEMENT` PASS with both objective values.

### Network
*Purpose:* explore the infrastructure.
- KPIs: nodes, links (rail vs road), gateway throughput, plant demand.
- Big map with the same controls as Overview.
- **Corridor Facilities Directory:** filter by name, type and region; **Inspect** opens the node drawer.
- **Facility Connectivity:** links for the selected node.

**Check:** filter "Chennai" → Inspect → the drawer opens with that port's details.

### Node drawer (click any node, or Inspect)
- **Current Disruptions** with Apply & Fix / Reopen Alert.
- **Shipments Moving Through Here** from the current plan.
- **Supporting Context & Past Cases:** cited evidence.
- **Normal Traffic & Recovery Outlook:** the line *"Measured from IMF PortWatch (dates) · recovery curve from N real disruptions since 2019"* proves the numbers are live.

**Check:** open Chennai (Madras). It should say about 21 real disruptions (one of them is Cyclone Michaung, Dec 2023).

### Forecast
- KPIs: ports below baseline, weather alerts, plants near line-stop, PortWatch data days.
- **Port activity (measured):** choose a port in the dropdown.
- **7-day vessel-call forecast** with a 90% band. The text says honestly whether the band has a statistical guarantee ("split-conformal") or is a plain residual interval (too little history).
- **Plant time-to-line-stop:** cover, delay, margin and risk per plant.
- **Weather forecast at network nodes** (after Sync feeds).

### Risk
- KPIs: active disruptions, perception confidence, weather alerts, live adapters (e.g. 4/4).
- **Multi-Source Ingestion Pipeline Feeds:** one tile per source with a tag: **LIVE**, **FALLBACK** (= sample data) or **OFFLINE** (source unreachable; nothing substituted).
- **Corroborated Disruption Incidents:** each event with severity, target node, confidence and sources; **Optimize** plans for it, **Apply & Fix** mitigates it.
- **Scenario Ingestion Workbench:** paste a real headline and text, choose trust tier and parser, then **Ingest Signal & Run Optimization**. Presets include a red-team prompt-injection test (it should be treated as data, not obeyed).

**Check:** after Sync feeds, the feed tiles should say LIVE. FALLBACK means you are looking at sample data.

### Optimise
- KPIs: objective cost, unmet demand, rail shift, verifier gate.
- **Formulation & Constraints:** solver, risk objective (Deterministic / Expected cost / CVaR), propagation tier, scenario sampling, Monte-Carlo count, controller policy, cost budget λ, then **Solve Optimal Flow Allocation**.
- **Before vs After:** exposure without mitigation vs the plan. **Compare vs Deterministic Baseline** solves both and shows the CVaR hedge.
- **Tabs:** allocations, L1–L3 assertions, **Decision Memory Approval** (Approve & Apply / Save Edits with Overrides / Reject; recorded in the audit log), **What-If Sandbox** (pick a node, cut capacity, see the cost / unmet / rail-share deltas).

**Check:** switch the risk objective to CVaR and solve. The verifier should show PASS, and the comparison should show the CVaR plan protecting the tail.

### Records
- **Executive Summary & Economics:** KPIs, **Data sources** (all 21 citations + the 5 model assumptions), and the **Executive Operational Briefing** with its grounding badge (NLI backend, % grounded).
- **Evidence & Playbooks Vector Search:** semantic search over indexed evidence and approved playbooks.
- **Operator Execution Audit Trace:** every Stage C step, plus two aligned charts (cost, evidence sufficiency); click a step to inspect it.
- **Phase 8 Benchmark Results:** empty until `scripts/run_ablations.py` has been run.
- **Export Plan CSV.**

### Global
- **⌘K / Ctrl K:** search ports, plants and events.
- **Bell:** Active Incidents, Corridor Weather Radar, Operational Telemetry Feed.
- **Sync feeds:** pulls GDACS, news, weather and PortWatch now. **Refresh FX:** updates USD/INR.

---

## 5. Demo flow (about 10 minutes)

**Before you start (on the demo computer):** backend running in **live** mode with `.env` and `ASCI_DATA_DIR` set (see §6).
Start it a couple of minutes early: the first PortWatch calibration (about 40 s) runs in the background. Then:
- Open **Network**, click a port, and confirm the "Measured from IMF PortWatch" line.
- Click **Sync feeds**, then check that Risk shows **LIVE** tags.
- Keep one real recent disruption headline ready to paste as a backup.

| # | Do | Say | Expect |
|---|---|---|---|
| 1 | **Routes** → click *Chennai Port → Hyundai Irungattukottai* | "A planner asks: what's the best way to move parts right now?" | Recommended route in green, with the reason; disrupted options ranked lower. |
| 2 | Click **Sync feeds** (top right) | "ASCI pulls live alerts, Indian news, weather at every node and AIS ship counts." | Status line shows the sync time. |
| 3 | **Risk** | "Each source is live. Reports are matched to real nodes and corroborated." | Feed tiles say LIVE; the incidents list shows events with severity and sources. If none hit the network today: paste your backup headline in the **Workbench** and click **Ingest Signal & Run Optimization**. |
| 4 | On an incident, **Optimize** | "One click runs the full pipeline: perceive, propagate, gather evidence, optimise, verify, explain." | Goes to the plan; the Overview pipeline shows six ticks. |
| 5 | **Overview** | "The map shows the disruption and the rerouted flows. Rail versus road share, unmet demand, plant risk." | Coral/amber nodes; blue/teal flows; demand met about 100%. |
| 6 | Overview → **L1–L3 Math Checks** | "We don't trust one solver: OR-Tools and HiGHS solve independently and must agree, plus capacity and flow-conservation checks." | `DUAL_SOLVER_AGREEMENT` PASS with both numbers. |
| 7 | Click the disrupted **port** on the map | "Recovery expectations aren't guessed: they're measured from every real disruption at this port since 2019." | Drawer: "recovery curve from N real disruptions since 2019". Mention Cyclone Michaung at Chennai/Ennore. |
| 8 | **Optimise** → risk objective **CVaR** → Solve → **Compare vs Deterministic Baseline** | "CVaR plans for the bad tail, not just the average." | Comparison of the hedged vs unhedged plan. |
| 9 | **What-If Sandbox** tab: cut a port to 30% | "Planners can stress-test before acting." | Cost / unmet demand / rail-share deltas. |
| 10 | **Records → Executive Summary**: the briefing | "The AI briefing is fact-checked sentence by sentence; fake citations are stripped." | Briefing with a "% grounded" badge and citations. |
| 11 | Optimise → **Decision Memory Approval** → Approve & Apply | "Human in the loop: the approval becomes a reusable playbook." | Status: decision saved, event mitigated, playbook indexed. |
| 12 | **Records → Audit Trace** | "Every step is logged with its cost: full auditability." | Step list and two small charts. |

**If the internet fails:** run `POST /ingest/replay` (or `run_demo.py --preload` with the offline flag) and say clearly
that this is **sample data**: the Risk tiles will show FALLBACK.

**Avoid in the demo:** Records → *Phase 8 Benchmark Results* (empty unless benchmarks were run).

---

## 6. Running it on the demo computer

**Requirements:** Python **3.11–3.13** (3.15 has no OR-Tools build with the legacy solver), Node 18+.

```bash
python -m venv .venv && source .venv/bin/activate        # Windows: .venv\Scripts\Activate.ps1
pip install -e .                                          # includes truststore
pip install -e ".[ml]"                                    # optional: neural RAG / NLI models (~800 MB download)
cd frontend && npm install && npm run build && cd ..
cp .env.example .env                                      # then edit .env
```

Set at least these in `.env`:
```
ASCI_NETWORK_SCALE=v2_india      # the shared .env had v1_corridor: that is the synthetic South-India test network
ASCI_DATA_DIR=./local_data       # persists events, decisions, calibration across restarts
ASCI_LIVE_FEEDS_ENABLED=true
GROQ_API_KEY=...                 # LLM briefing and extraction
TOMTOM_API_KEY=...               # live road speeds
```

Run (one port, the built UI is served by the backend):
```bash
python -m uvicorn backend.app.main:app --host 0.0.0.0 --port 8000
# open http://localhost:8000
```
For UI development with hot reload instead: also run `cd frontend && npm run dev` and open http://localhost:5173.

**Pre-flight checklist**
- [ ] `http://localhost:8000/health` returns `"status": "healthy"`, `"network_scale": "v2_india"`.
- [ ] `http://localhost:8000/llm/status` shows `"active_provider": "groq"`.
- [ ] `http://localhost:8000/ports/calibration` lists 16 ports (13 with `portwatch_history_episodes`).
- [ ] Sync feeds, then the Risk tiles show LIVE.
- [ ] One plan solves with verifier PASS.

**Useful settings:** `ASCI_API_KEY` (require an `X-API-Key` header on changes; the UI sends `VITE_ASCI_API_KEY`),
`ASCI_CORS_ORIGINS`, `ASCI_PORTWATCH_CALIBRATION=0` (skip calibration), `ASCI_OFFLINE=1` (no network, no model downloads).

---

## 7. Everything that changed in this round

Tests went from **223 to 235** (all passing), with lint clean and the frontend build passing. A 55-call API smoke test
exercises every endpoint. The only expected "failure" is the empty Phase 8 report.

### 7.1 Bugs fixed: backend, RAG, LLM

| Area | Fix |
|---|---|
| Startup | Optimiser crashed on OR-Tools 10 (module moved). Now works on 9.x and 10.x; pinned `<11`. |
| RAG leakage | Historical replays retrieved documents written *after* the event (a Michaung post-mortem). New `evidence_time_cutoff` (on by default). |
| RAG rewrite | Query rewrite never added better evidence (it appended, then cut to 3). Now merges and keeps the best 3. |
| LLM client | An empty Groq reply became the text "None"; there were no retries on rate limits (429/5xx); the Gemini key was in the URL. All fixed. |
| Fact-check (NLI) | Only the first 12 premise sentences were checked and solver facts came last, so true numeric claims were rejected; "1,234" vs "1234.0" counted as a contradiction. Fixed. |
| Briefing | The headline was never fact-checked; an all-rejected summary was shipped anyway; auto-added citations counted as the model's. Fixed and labelled. |
| Concurrency | The time-series DB had no lock; the vector index could change mid-search and could corrupt on a crash; live telemetry could change the graph mid-solve. Locks and atomic saves added. |
| Replay | "Reproducible" replay pulled live TomTom traffic. Now disabled in replay. |
| App startup | The app was built twice at import. Now lazy. |
| What-If | Ran on the wrong network size; "deltas" were absolute values. Fixed. |
| Outcomes | Recording a TEU outcome overwrote that day's real ship count with 0 (showed "−100%"). Fixed. |
| Settings | `.env` model names were ignored (read too early). Fixed. |
| Stage A | Plurals ("floods", "strikes") not detected; "36 hours … 2 days" took the days. Fixed. |
| Defaults | A real 0 demand became 500 (`x or 500`). Fixed in 11 places. |
| Benchmarks | Pass/fail `assert`s vanished under `python -O`. Now explicit errors. |

### 7.2 Research and benchmark correctness

| Item | Before → after |
|---|---|
| Retrieval ablation (Study 3) | The answer label was in both the documents and one variant's query (rigged recall). Labels are now hidden; the timeseries variant reranks by measured recovery. Result: 0.50 vs **1.00** recall, earned honestly. |
| Claim support metric | Identical for every variant by construction. Now measured on the claims each variant keeps (0.25 → 0.50 → 1.00). |
| Policy calibration | Temperature tuned and calibration error reported on the same data. Now separate halves. |
| Monte Carlo | Tail draws over-weighted (20% of the weight for 10% of the probability). Proper stratified weights now. |
| Forecast bands | Called "split-conformal" without the guarantee. Now real split conformal when the data allows; otherwise honestly labelled. |
| Held-out evaluation | Unmet demand ignored realised capacity. Added a *capacity-capped recourse* evaluation; the risk study reports both. |
| GNN | Networks of the same size shared one model; training inputs didn't match inference. Fixed. |
| Metrics | Dual-solver gap missing on FAIL; non-optimal solver results accepted; Tier-1/2 comparison mixed groups; AUROC reported 1.0 when undefined; Gate G4 passed an empty audit. All fixed. |
| Finding for the team | The *sufficiency gate* never triggers a second retrieval (supported 0% vs 100% for fixed retrieval): its threshold needs tuning. |

### 7.3 New features

- **Recommended route:** routes ranked by *avoidable* disruption exposure, then time, then cost; source/destination disruptions shown once; shareable `?from=&to=` links.
- **Live port baselines and recovery curves** from the full IMF PortWatch history (2019 onward, about 46k days): weekly auto-refresh, `POST /ports/calibrate`, `GET /ports/calibration`, and provenance in the node drawer. Validated: it independently detects Cyclones Michaung and Biparjoy, the Thoothukudi floods and the 2020 lockdown.
- **Optional API key** (`ASCI_API_KEY`) and configurable CORS (`ASCI_CORS_ORIGINS`).
- **truststore:** live feeds work behind corporate HTTPS proxies (Zscaler etc.).
- **"Active disruptions"** now means unresolved, matching the nav badge; the date range scopes "new".

### 7.4 UI redesign (same features, new look)

Every page, tab, drawer and workflow from before is still there; only the presentation changed.
- **Look:** mitigata.com style: white cards, hairline borders, Inter font, uniform dark headings, green section labels, mono caps tags, green primary button.
- **Navigation:** sticky top bar grouped by section with a sliding active indicator, mobile menu, real browser back/forward, page transitions (respects reduced-motion), ⌘K search, footer pinned to the bottom.
- **Charts:** rebuilt to a data-viz spec: solid hairline grid, 2px lines, direct end labels, hover crosshair with tooltip, **Table view** on every chart, and a colour-blind-validated palette with fixed colours for road and rail.
  - Port-calls chart now emphasises *observed* calls (it was emphasising the average).
  - Road/rail donut → split bar.
  - Trace chart: one plot with two hidden scales → two aligned panels.
- **Map:** frames India on load (was zoomed out to Iran and Hong Kong); no card-in-card.
- **Frontend bugs:** the dev proxy was missing 4 API routes (Routes page broken under `npm run dev`); overlapping plan requests could approve the wrong plan; the node drawer read the wrong field names; `?tab=constructor` crashed the app; evidence/route searches could show stale results; trace polling ran forever; the request helper dropped headers.

### 7.5 New and changed files (main ones)

- **New**
  - `frontend/src/theme.ts`
  - `src/asci/utils/net.py`
  - `src/asci/ingestion/portwatch_history.py`
  - `docs/DATA_PROVENANCE.md`, `docs/PROJECT_GUIDE.md`
  - `tests/unit/test_bugfix_regressions.py`, `tests/unit/test_port_calibration.py`
- **Heavily changed**
  - `src/asci/api/main.py`, `src/asci/uskl/timeseries_store.py`, `src/asci/uskl/forecasting.py`
  - `src/asci/stages/stage_c_controller.py`, `src/asci/stages/stage_d_optimiser.py`
  - `src/asci/llm/*`, `src/asci/benchmarks/ablations/*`
  - `frontend/tailwind.config.js`, `frontend/src/index.css`, `frontend/src/App.tsx`
  - `frontend/src/components/charts/Charts.tsx`, `frontend/src/components/layout/TopNavbar.tsx`, `frontend/src/components/RoutePlannerView.tsx`
- **Dependencies:** added `truststore`, `@fontsource-variable/inter`; removed two unused font packages.

---

## 8. Known limitations and open items

| Item | Owner / next step |
|---|---|
| Michaung replay retrieves no evidence: the whole corpus postdates Dec 2023 | Team: add pre-2023 SOPs and reports (NDMA guidelines, Vardah 2016, Gaja 2018, Chennai floods 2015). |
| Sufficiency gate threshold never fires | Tune `gate_threshold`; re-run Study 3. |
| Five model parameters are assumptions | See DATA_PROVENANCE.md for how each could become live. |
| Learned controller trained on synthetic episodes | Retrain on logged real decisions once enough accumulate. |
| Plan decomposition is not reconciled with the LP total; an injected plan's cost isn't recomputed | Code follow-up. |
| Stage B overstates spare capacity on shared bottlenecks | Code follow-up (max-flow residual). |
| Benchmark confidence intervals with about 12 cases are unreliable | More cases, or BCa / t-intervals. |
| Frontend bundle is 1.1 MB | Lazy-load map libraries. |
| All benchmark numbers changed after these fixes | **Re-run before quoting anything.** |
| The project folder is not a git repository | `git init` and commit. |

---

## 9. API quick reference

| Method | Path | Purpose |
|---|---|---|
| GET | `/health`, `/llm/status` | System status, active LLM |
| GET | `/registry`, `/network`, `/sources` | Nodes, links, citations and assumptions |
| POST | `/ingest/live` / `/ingest/replay` | Pull live feeds / load sample feeds |
| GET | `/feeds/status` | Per-source fetch mode (`live*` / `fallback` / `unavailable` = UI tag OFFLINE) |
| POST, GET | `/events`, `/events/{id}` | Ingest a report; list / get events |
| POST | `/events/{id}/plan` | Run the full pipeline (controller mode, risk mode, tier…) |
| POST | `/events/{id}/mitigate`, `/events/{id}/reopen` | Apply a plan / reopen |
| GET | `/plans/{id}`, `/traces/{session}` | Plan details, operator trace |
| POST, GET | `/decisions` | Approve / edit / reject; audit log |
| GET | `/routes?source=&destination=` | Ranked routes with the recommendation |
| GET | `/ports/activity`, `/ports/{id}/forecast` | PortWatch calls, 7-day forecast |
| POST, GET | `/ports/calibrate`, `/ports/calibration` | Refit / inspect live baselines and recovery curves |
| POST, GET | `/outcomes`, `/outcomes/{id}` | Record real outcomes (learning loop L1) |
| POST | `/whatif` | Sensitivity re-optimisation |
| GET | `/evidence/search`, `/evidence/{id}` | Evidence search and detail |
| POST | `/telemetry/refresh` | FX + weather + traffic refresh |

Interactive docs: `http://localhost:8000/docs`.

---

## 10. Troubleshooting

| Symptom | Cause / fix |
|---|---|
| Risk tiles say **FALLBACK** | Sample data loaded (replay). Click **Sync feeds** with internet on. |
| Tiles say **OFFLINE**, logs show `CERTIFICATE_VERIFY_FAILED` | HTTPS proxy; make sure `truststore` is installed (`pip install -e .`). |
| Briefing says "deterministic" | No LLM key, or the LLM toggle is off. Check `/llm/status`. |
| Node drawer has no "Measured from IMF PortWatch" line | Calibration not finished or offline. Check `/ports/calibration`, or `POST /ports/calibrate`. |
| Data gone after restart | `ASCI_DATA_DIR` not set (in-memory mode). |
| `ImportError: pywraplp` | Python 3.15 / OR-Tools 10 rc. Use Python 3.11–3.13. |
| Phase 8 tab empty | Run `python scripts/run_ablations.py` first. |
