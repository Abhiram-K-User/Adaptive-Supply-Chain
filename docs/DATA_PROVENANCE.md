# Data provenance: what is live, what is not, and why

Scope: the national network (`ASCI_NETWORK_SCALE=v2_india`) running in **live mode** (internet on, *Sync feeds*).
In **demo/replay mode** (`/ingest/replay`, `run_demo.py --preload` with the offline flag) the events, news,
weather and port activity come from `data/feeds/*_sample.json` / `portwatch_daily_sample.csv`. Those files
are **made up** (e.g. "Cyclone MICHAUNG-26" dated Nov 2026, invented URLs) and must never be presented as real.

## Live (real, fetched at run time)

| Data | Source | Refresh |
|---|---|---|
| Disruption events | GDACS alerts, GDELT + Google News India RSS | Each *Sync feeds* |
| Weather at every node | Open-Meteo forecast | Each *Sync feeds* |
| Daily ship calls per port | IMF PortWatch (AIS) | Each *Sync feeds* |
| Port baselines (normal calls/day) | IMF PortWatch, rolling last 365 days | Weekly (auto) or `POST /ports/calibrate` |
| Port recovery curves | Mean of real drop-and-recovery episodes in PortWatch since 2019 | Weekly (auto) or `POST /ports/calibrate` |
| USD/INR rate | ECB via Frankfurter API | Hourly cache |
| Road traffic speed | TomTom Traffic Flow (needs `TOMTOM_API_KEY`) | 15-min cache |
| Briefing text | Groq / Gemini / OpenAI / Ollama (needs key) | Per plan |

If a live source is unreachable it is reported as **unavailable**; it is never silently replaced by sample data.
Per-port calibration provenance (window, episodes, date): `GET /ports/calibration`, and in the port drawer.

## Real but static (measured once, when the network was built)

| Data | Why static |
|---|---|
| Ports, depots, plants and their links (46 nodes, 173 links) | Infrastructure changes slowly; rebuilt with `scripts/build_india_network.py`. 21 cited sources (Records → Data sources). |
| Road distances | OSRM over OpenStreetMap at build time. |
| Plant capacities, port TEU throughput, freight cost per km | Published annual figures (cited). |

## Not real (assumptions or synthetic), with reason

| Value | Status | Reason / path to make it real |
|---|---|---|
| TEU per container trailer | Constant | Physical fact (one 40 ft or two 20 ft boxes); no need. |
| Tonnes per TEU | Assumption | Could be monthly from Indian Ports Association cargo vs container stats. |
| TEU per vehicle | Assumption | No public plant-level data; could be estimated monthly from DGCI&S imports ÷ SIAM production. |
| Rail rakes per day | Assumption | CONCOR / Indian Railways publish no open API; needs scraping or a data agreement. |
| Days of inventory cover | Assumption | Company-internal; only available from a carmaker partner. |
| Recovery curve for JNPA, Kattupalli, Vizhinjam | Default prior | Fewer than 3 measurable disruptions in PortWatch (too sparse / too stable). |
| Learned controller policy | Synthetic | Trained on simulated episodes; retrain on logged real decisions once hundreds accumulate. |
| Disruption scenarios | Simulated by design | They describe possible futures; their inputs (severity, recovery curves, forecast error) are real in live mode. |
| Benchmark networks `v0_core`, `v1_corridor`, playbook corpus | Authored test data | Used only by the research benchmarks, not by the national network. |

## Network note

Behind HTTPS-inspecting proxies (e.g. Zscaler) Python must use the OS certificate store or every live feed fails
with `CERTIFICATE_VERIFY_FAILED`. The app does this automatically via `truststore` (opt out: `ASCI_SYSTEM_TRUSTSTORE=0`).
