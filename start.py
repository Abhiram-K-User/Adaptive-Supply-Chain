#!/usr/bin/env python3
"""
ASCI one-command launcher (Windows, macOS, Linux). Standard library only.

    python start.py              set up anything missing, check readiness, start, print links
    python start.py --check      only report what is missing / not working (does not start)
    python start.py --open       also open the app in the browser
    python start.py --demo       load the bundled SAMPLE feeds (made-up data, for offline demos only)
    python start.py --dev        also start the Vite dev server (hot reload) on :5173
    python start.py --ml         also install the optional neural RAG / NLI models (~800 MB on first run)
    python start.py --port 8010  use another port

Windows: double-click start.bat. macOS/Linux: ./start.sh
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
import venv
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
FRONTEND = ROOT / "frontend"
IS_WIN = os.name == "nt"
VENV = Path(os.environ.get("ASCI_VENV_DIR") or ROOT / ".venv")
VENV_PY = VENV / ("Scripts/python.exe" if IS_WIN else "bin/python")
STAMP = VENV / ".asci_install_stamp"

if IS_WIN:
    os.system("")  # enable ANSI colours in the Windows console

_COLOR = sys.stdout.isatty() or IS_WIN
OK, WARN, FAIL, INFO = ("[ OK ]", "[WARN]", "[FAIL]", "[ .. ]")
problems: list[str] = []
warnings: list[str] = []


def _c(code: str, text: str) -> str:
    return f"\033[{code}m{text}\033[0m" if _COLOR else text


def ok(msg: str) -> None:
    print(f"  {_c('32', OK)} {msg}")


def warn(msg: str, fix: str = "") -> None:
    print(f"  {_c('33', WARN)} {msg}" + (f"\n         -> {fix}" if fix else ""))
    warnings.append(msg + (f" ({fix})" if fix else ""))


def fail(msg: str, fix: str = "") -> None:
    print(f"  {_c('31', FAIL)} {msg}" + (f"\n         -> {fix}" if fix else ""))
    problems.append(msg + (f" ({fix})" if fix else ""))


def info(msg: str) -> None:
    print(f"  {_c('36', INFO)} {msg}")


def section(title: str) -> None:
    print(f"\n{_c('1', title)}")


def run(cmd: list[str], cwd: Path = ROOT, quiet: bool = True) -> bool:
    try:
        res = subprocess.run(cmd, cwd=cwd, capture_output=quiet, text=True)
    except FileNotFoundError:
        return False
    if res.returncode != 0 and quiet:
        tail = ((res.stdout or "") + (res.stderr or "")).strip().splitlines()[-15:]
        print("\n".join("         | " + line for line in tail))
    return res.returncode == 0


# --------------------------------------------------------------------------------------------- setup
def check_python() -> bool:
    section("1. Python")
    v = sys.version_info
    label = f"{v.major}.{v.minor}.{v.micro} ({sys.executable})"
    if (v.major, v.minor) < (3, 11):
        fail(f"Python {label} is too old", "install Python 3.12 from python.org, then re-run start.bat / start.sh")
        return False
    if (v.major, v.minor) > (3, 13):
        warn(f"Python {label} is newer than tested (3.11-3.13)", "works, but OR-Tools may need a pre-release; 3.12 is safest")
    else:
        ok(f"Python {label}")
    return True


def ensure_venv(install_ml: bool) -> bool:
    section("2. Python environment and dependencies")
    if not VENV_PY.exists():
        info(f"creating virtual environment in {VENV} ...")
        venv.EnvBuilder(with_pip=True).create(VENV)
    if not VENV_PY.exists():
        fail("could not create the virtual environment")
        return False
    ok(f"virtual environment: {VENV}")

    digest = hashlib.sha256()
    for f in ("pyproject.toml", "requirements.txt"):
        digest.update((ROOT / f).read_bytes())
    want = digest.hexdigest() + (":ml" if install_ml else "")
    if STAMP.exists() and STAMP.read_text().strip() == want:
        ok("dependencies already installed (unchanged since last run)")
        return True

    info("installing dependencies (first run can take a few minutes: PyTorch, OR-Tools) ...")
    run([str(VENV_PY), "-m", "pip", "install", "-q", "--upgrade", "pip"])
    target = ".[ml]" if install_ml else "."
    if not run([str(VENV_PY), "-m", "pip", "install", "-q", "-e", target]):
        fail("pip install failed (see output above)", "check internet / proxy, then re-run")
        return False
    STAMP.write_text(want)
    ok("dependencies installed" + (" (with neural ML models)" if install_ml else ""))
    return True


def _newest_mtime(paths: list[Path]) -> float:
    newest = 0.0
    for p in paths:
        if p.is_file():
            newest = max(newest, p.stat().st_mtime)
        elif p.is_dir():
            for f in p.rglob("*"):
                if f.is_file():
                    newest = max(newest, f.stat().st_mtime)
    return newest


def ensure_frontend() -> bool:
    section("3. Web UI (React build)")
    npm = shutil.which("npm")
    dist_index = FRONTEND / "dist" / "index.html"
    sources = [FRONTEND / "src", FRONTEND / "index.html", FRONTEND / "package.json",
               FRONTEND / "tailwind.config.js", FRONTEND / "vite.config.ts"]
    up_to_date = dist_index.exists() and dist_index.stat().st_mtime >= _newest_mtime(sources)
    if up_to_date:
        ok("UI build is up to date (frontend/dist)")
        return True
    if not npm:
        if dist_index.exists():
            warn("UI build may be out of date and Node.js/npm is not installed", "install Node.js 18+ from nodejs.org")
            return True
        fail("UI is not built and Node.js/npm is not installed",
             "install Node.js 18+ (nodejs.org), then re-run; the API still works at /docs")
        return False
    if not (FRONTEND / "node_modules").exists():
        info("installing UI packages (npm install) ...")
        if not run([npm, "install", "--no-audit", "--no-fund"], cwd=FRONTEND):
            fail("npm install failed (see output above)")
            return False
    info("building the UI (npm run build) ...")
    if not run([npm, "run", "build"], cwd=FRONTEND):
        fail("UI build failed (see output above)")
        return False
    ok("UI built (frontend/dist)")
    return True


# ------------------------------------------------------------------------------------------- .env
def read_env() -> dict[str, str]:
    env_file = ROOT / ".env"
    values: dict[str, str] = {}
    if env_file.exists():
        for raw in env_file.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if line and not line.startswith("#") and "=" in line:
                key, val = line.split("=", 1)
                values[key.strip()] = val.strip().strip("'\"")
    return values


def mask(value: str) -> str:
    return f"set ({value[:4]}...{len(value)} chars)" if value else "not set"


def check_env() -> dict[str, str]:
    section("4. Configuration (.env)")
    env_file = ROOT / ".env"
    if not env_file.exists():
        shutil.copy(ROOT / ".env.example", env_file)
        warn(".env was missing; created it from .env.example", "add your GROQ_API_KEY and TOMTOM_API_KEY to .env")
    else:
        ok(".env found")
    env = read_env()

    scale = env.get("ASCI_NETWORK_SCALE", "")
    if scale == "v2_india":
        ok("ASCI_NETWORK_SCALE=v2_india (national network, built from public data)")
    else:
        warn(f"ASCI_NETWORK_SCALE={scale or '(empty)'}: not the national network",
             "set ASCI_NETWORK_SCALE=v2_india (v0_core / v1_corridor are synthetic test networks)")

    if env.get("ASCI_DATA_DIR"):
        ok(f"ASCI_DATA_DIR={env['ASCI_DATA_DIR']} (events, decisions and calibration persist)")
    else:
        warn("ASCI_DATA_DIR is empty: everything is lost on restart", "set ASCI_DATA_DIR=./local_data")

    llm_keys = {k: env.get(k, "") for k in ("GROQ_API_KEY", "GEMINI_API_KEY", "OPENAI_API_KEY")}
    if any(llm_keys.values()):
        for k, v in llm_keys.items():
            if v:
                ok(f"{k} {mask(v)}")
    else:
        warn("no LLM key (GROQ_API_KEY / GEMINI_API_KEY / OPENAI_API_KEY)",
             "briefings fall back to the deterministic template; add GROQ_API_KEY for AI briefings")

    if env.get("TOMTOM_API_KEY"):
        ok(f"TOMTOM_API_KEY {mask(env['TOMTOM_API_KEY'])}")
    else:
        warn("TOMTOM_API_KEY not set", "road speeds use weather only; add a key for live traffic")

    if env.get("ASCI_OFFLINE", "").lower() in ("1", "true", "yes"):
        warn("ASCI_OFFLINE=1: no live data will be fetched", "remove ASCI_OFFLINE for a live demo")
    if env.get("ASCI_LIVE_FEEDS_ENABLED", "true").lower() in ("0", "false", "no"):
        warn("ASCI_LIVE_FEEDS_ENABLED=false", "set to true for live feeds")
    return env


# --------------------------------------------------------------------------------------- network
_PROBE = r"""
import json, sys
try:
    from asci.utils.net import use_system_trust_store; use_system_trust_store()
except Exception:
    pass
import httpx
targets = json.loads(sys.argv[1]); out = {}
for name, url in targets.items():
    try:
        r = httpx.get(url, timeout=10, follow_redirects=True)
        out[name] = [True, r.status_code]
    except Exception as e:
        out[name] = [False, type(e).__name__ + ": " + str(e)[:120]]
print(json.dumps(out))
"""


def check_internet(env: dict[str, str]) -> None:
    section("5. Live data sources (internet)")
    if not VENV_PY.exists():
        warn("skipped (environment not ready)")
        return
    targets = {
        "IMF PortWatch (ship calls)": "https://services9.arcgis.com/weJ1QsnbMYJlCHdG/arcgis/rest/services/Daily_Ports_Data/FeatureServer/0?f=json",
        "GDACS (disaster alerts)": "https://www.gdacs.org/",
        "GDELT (news)": "https://api.gdeltproject.org/api/v2/doc/doc?query=port&mode=ArtList&maxrecords=1&format=json",
        "Google News RSS": "https://news.google.com/rss/search?q=port+india",
        "Open-Meteo (weather)": "https://api.open-meteo.com/v1/forecast?latitude=13&longitude=80&daily=rain_sum",
        "ECB FX (USD/INR)": "https://api.frankfurter.app/latest?from=USD&to=INR",
    }
    if env.get("GROQ_API_KEY"):
        targets["Groq (LLM)"] = "https://api.groq.com/openai/v1/models"
    if env.get("TOMTOM_API_KEY"):
        targets["TomTom (traffic)"] = "https://api.tomtom.com/"
    try:
        res = subprocess.run([str(VENV_PY), "-c", _PROBE, json.dumps(targets)], capture_output=True,
                             text=True, timeout=120, cwd=ROOT, env={**os.environ, "PYTHONPATH": str(ROOT / "src")})
        results = json.loads(res.stdout.strip().splitlines()[-1])
    except Exception as exc:  # noqa: BLE001
        warn(f"could not run the network check: {exc}")
        return
    for name, (reachable, detail) in results.items():
        if reachable:
            ok(f"{name}: reachable")
        elif "CERTIFICATE_VERIFY_FAILED" in str(detail):
            fail(f"{name}: TLS certificate rejected (corporate HTTPS proxy?)",
                 "re-run start (installs 'truststore'); if it persists, ask IT for the proxy root certificate")
        elif name.startswith("GDELT"):
            warn(f"{name}: not reachable ({detail})", "news falls back to Google News RSS automatically")
        else:
            warn(f"{name}: not reachable ({detail})", "that feed will show OFFLINE in the Risk page")


# ----------------------------------------------------------------------------------------- server
def port_in_use(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


def get_json(url: str, timeout: float = 5.0, method: str = "GET") -> dict | list | None:
    try:
        req = urllib.request.Request(url, method=method)
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, ValueError, OSError):
        return None


def print_links(base: str, dev: bool) -> None:
    ui = "http://localhost:5173" if dev else base
    section("Links")
    rows = [
        ("App (Routes, landing page)", f"{ui}/"),
        ("Overview", f"{ui}/?tab=overview"),
        ("Network", f"{ui}/?tab=network"),
        ("Forecast", f"{ui}/?tab=forecasting"),
        ("Risk", f"{ui}/?tab=risk"),
        ("Optimise", f"{ui}/?tab=optimization"),
        ("Records", f"{ui}/?tab=analytics"),
        ("Demo route (recommended)", f"{ui}/?tab=routes&from=PORT_CHENNAI&to=PLANT_HYUNDAI_CHENNAI"),
        ("API docs (Swagger)", f"{base}/docs"),
        ("Health", f"{base}/health"),
        ("LLM status", f"{base}/llm/status"),
        ("Feed status", f"{base}/feeds/status"),
        ("Port calibration (live baselines)", f"{base}/ports/calibration"),
    ]
    width = max(len(r[0]) for r in rows)
    for label, url in rows:
        print(f"  {label.ljust(width)}  {_c('36', url)}")


def readiness(base: str) -> None:
    section("6. Running system")
    health = get_json(f"{base}/health") or {}
    if health.get("status") == "healthy":
        ok(f"backend healthy · network {health.get('network_scale')} · persistence {health.get('persistence')}")
    else:
        fail("backend did not report healthy", f"open {base}/health")
    llm = get_json(f"{base}/llm/status") or {}
    if llm.get("configured"):
        ok(f"LLM active: {llm.get('active_provider')} ({llm.get('model')})")
    else:
        warn("LLM not configured: briefings use the deterministic template", "add GROQ_API_KEY to .env and restart")
    cal = get_json(f"{base}/ports/calibration") or {}
    ports = cal.get("ports") or []
    measured = sum(1 for p in ports if p.get("curve_source") == "portwatch_history_episodes")
    if ports:
        ok(f"port baselines live from PortWatch: {len(ports)} ports, {measured} with measured recovery curves")
    elif cal.get("running"):
        info("PortWatch calibration is running in the background (~1 min); check the 'Port calibration' link")
    elif cal.get("last_error"):
        warn(f"PortWatch calibration failed: {cal['last_error']}", "baselines fall back to build-time values")
    else:
        info("PortWatch calibration starts in the background; check the 'Port calibration' link in a minute")


def start(args: argparse.Namespace) -> int:
    base = f"http://localhost:{args.port}"
    if port_in_use(args.port):
        if (get_json(f"{base}/health") or {}).get("status"):
            section("ASCI is already running")
            readiness(base)
            print_links(base, dev=False)
            return 0
        fail(f"port {args.port} is used by another program", f"close it or run: python start.py --port {args.port + 10}")
        return 1

    section("Starting ASCI")
    child_env = {**os.environ, "PYTHONPATH": str(ROOT / "src")}
    log_path = ROOT / "logs" / "server.log"
    log_path.parent.mkdir(exist_ok=True)
    log_file = open(log_path, "w", encoding="utf-8")  # noqa: SIM115 - kept open for the server's lifetime
    server = subprocess.Popen(
        [str(VENV_PY), "-m", "uvicorn", "backend.app.main:app", "--host", "127.0.0.1", "--port", str(args.port)],
        cwd=ROOT, env=child_env, stdout=log_file, stderr=subprocess.STDOUT,
    )
    info(f"server output -> {log_path}")

    def log_tail() -> None:
        log_file.flush()
        lines = log_path.read_text(encoding="utf-8", errors="replace").splitlines()[-20:]
        print("\n".join("         | " + line for line in lines))
    procs = [server]
    for _ in range(180):
        if server.poll() is not None:
            fail("the backend exited during startup", f"full log: {log_path}")
            log_tail()
            return 1
        if (get_json(f"{base}/health", timeout=2) or {}).get("status"):
            break
        time.sleep(1)
    else:
        fail("the backend did not answer within 3 minutes", f"full log: {log_path}")
        log_tail()
        server.terminate()
        return 1
    ok(f"backend running on {base}")

    if args.demo:
        warn("--demo: loading the bundled SAMPLE feeds. This data is made up; do not present it as real.")
        get_json(f"{base}/ingest/replay?use_fallback=true", timeout=120, method="POST")
    if args.dev:
        npm = shutil.which("npm")
        if npm:
            procs.append(subprocess.Popen([npm, "run", "dev", "--", "--port", "5173"], cwd=FRONTEND))
            ok("UI dev server (hot reload) on http://localhost:5173")
        else:
            warn("--dev needs Node.js/npm")

    readiness(base)
    print_links(base, dev=args.dev)
    summary()
    if args.open:
        webbrowser.open(("http://localhost:5173" if args.dev else base) + "/?tab=overview")
    print(f"\n{_c('1', 'Press Ctrl+C to stop.')}  In the app, click 'Sync feeds' to pull live data.\n")
    try:
        while all(p.poll() is None for p in procs):
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        for p in procs:
            if p.poll() is None:
                p.terminate()
        print("Stopped.")
    return 0


def summary() -> None:
    section("Summary")
    if not problems and not warnings:
        ok("everything is set up")
        return
    for p in problems:
        print(f"  {_c('31', FAIL)} {p}")
    for w in warnings:
        print(f"  {_c('33', WARN)} {w}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Set up, check and start ASCI.")
    parser.add_argument("--check", action="store_true", help="only report problems, do not start")
    parser.add_argument("--open", action="store_true", help="open the app in the browser")
    parser.add_argument("--demo", action="store_true", help="load bundled SAMPLE feeds (made-up data)")
    parser.add_argument("--dev", action="store_true", help="also run the Vite dev server on :5173")
    parser.add_argument("--ml", action="store_true", help="install the optional neural RAG / NLI models")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()

    print(_c("1", "ASCI corridor desk: setup and launch"))
    if not check_python():
        summary()
        return 1
    env_ready = ensure_venv(args.ml)
    ui_ready = ensure_frontend()
    env = check_env()
    if env_ready:
        check_internet(env)

    if args.check:
        summary()
        return 1 if problems else 0
    if not env_ready:
        summary()
        return 1
    if not ui_ready:
        warn("starting without the web UI; the API is still available")
    return start(args)


if __name__ == "__main__":
    sys.exit(main())
