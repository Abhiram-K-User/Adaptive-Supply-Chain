"""Browser click-through rehearsal of the live national platform (Phase 9, Chromium via Playwright).

Starts the API (serving frontend/dist) on a free port with in-memory stores, then, as an operator:
  1. loads the control desk and checks the national network and PortWatch chart load
  2. clicks "Sync feeds" (live GDACS, news, weather, PortWatch) and waits for the plan it triggers
  3. opens every workspace tab, then approves the plan on the Optimise tab
  4. pastes a real-format report naming a network port in the Risk workbench, ingests and plans it
Fails on any page error, console error, HTTP >= 400 or error banner.

Prerequisites: `npm run build` in frontend/, `pip install playwright`, `playwright install chromium`.
Run: python scripts/rehearse_demo_ui.py [--headed] [--screenshots DIR]
"""
from __future__ import annotations

import argparse
import os
import re
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
from playwright.sync_api import Page, expect, sync_playwright

ROOT = Path(__file__).resolve().parent.parent
TABS = ["Routes", "Overview", "Network", "Inventory", "Forecast", "Suppliers", "Risk", "Optimise", "Records"]
PLAN_TIMEOUT_MS = 240_000
PASTED = ("Truckers' strike halts container movement at Mundra port",
          "Transporters stopped trailer movement at Mundra for two days, stranding import boxes.")


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Rehearsal:
    def __init__(self, page: Page, shots: Path | None):
        self.page, self.shots = page, shots
        self.errors: list[str] = []
        self.steps: list[str] = []
        page.on("pageerror", lambda e: self.errors.append(f"pageerror: {e}"))
        page.on("console", lambda m: m.type == "error" and self.errors.append(f"console: {m.text}"))
        page.on("response", lambda r: r.status >= 400 and self.errors.append(f"HTTP {r.status} {r.request.method} {r.url}"))

    def ok(self, msg: str) -> None:
        print(f"[OK]   {msg}", flush=True)
        self.steps.append(msg)

    def shot(self, name: str) -> None:
        if self.shots:
            self.page.screenshot(path=str(self.shots / f"{name}.png"), full_page=True)

    def tab(self, label: str) -> None:
        # Desktop tab buttons; the Risk tab may carry an alert-count badge ("Risk 5").
        self.page.get_by_role("navigation").get_by_role("button", name=re.compile(rf"^{label}\s*\d*$")).click()
        self.page.wait_for_timeout(500)

    def wait_plan(self, trigger, tag: str) -> dict:
        with self.page.expect_response(lambda r: r.request.method == "POST" and re.search(r"/events/[^/]+/plan$", r.url) is not None,
                                       timeout=PLAN_TIMEOUT_MS) as info:
            trigger()
        res = info.value
        body = res.json()
        assert res.status == 200, f"{tag}: plan HTTP {res.status}"
        assert body["verification"]["passed"], f"{tag}: verifier did not pass"
        self.ok(f"{tag}: plan {body['plan']['plan_id']} verified ({body['step_count']} steps, "
                f"{len(body['plan']['allocations'])} allocations)")
        return body

    def tour_and_approve(self, tag: str) -> None:
        for label in TABS:
            self.tab(label)
            self.shot(f"{tag}_{label.lower()}")
        self.ok(f"{tag}: rendered all {len(TABS)} tabs")
        self.tab("Optimise")
        self.page.get_by_role("button", name=re.compile(r"Decision Memory Approval")).click()
        with self.page.expect_response(lambda r: r.request.method == "POST" and r.url.endswith("/decisions"),
                                       timeout=30_000) as info:
            self.page.get_by_role("button", name=re.compile(r"^\s*Approve", re.I)).first.click()
        assert info.value.status == 201, f"{tag}: decision HTTP {info.value.status}"
        self.tab("Overview")
        expect(self.page.get_by_text(re.compile(r"Decision #\d+ \(APPROVE\)"))).to_be_visible(timeout=15_000)
        self.ok(f"{tag}: operator APPROVE recorded")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--headed", action="store_true")
    ap.add_argument("--screenshots", type=Path)
    args = ap.parse_args()
    if not (ROOT / "frontend" / "dist" / "index.html").exists():
        print("frontend/dist missing: run `npm run build` in frontend/ first")
        return 2
    if args.screenshots:
        args.screenshots.mkdir(parents=True, exist_ok=True)

    port = free_port()
    env = {**os.environ, "ASCI_NETWORK_SCALE": "v2_india", "ASCI_LLM_PROVIDER": "deterministic", "ASCI_DATA_DIR": "",
           "ASCI_LIVE_POLL_INTERVAL_SECONDS": "0", "PYTHONPATH": str(ROOT / "src")}
    server = subprocess.Popen([sys.executable, "-m", "uvicorn", "backend.app.main:app", "--port", str(port)],
                              cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
    base = f"http://127.0.0.1:{port}"
    r: Rehearsal | None = None
    try:
        for _ in range(120):
            try:
                if httpx.get(f"{base}/health", timeout=1).status_code == 200:
                    break
            except httpx.HTTPError:
                pass
            time.sleep(0.5)
        else:
            print("API did not start")
            return 1

        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=not args.headed)
            page = browser.new_page(viewport={"width": 1440, "height": 900})
            r = Rehearsal(page, args.screenshots)
            try:
                page.goto(base + "/", wait_until="networkidle")
                print("\n-- Route finder (landing page) --")
                page.get_by_placeholder(re.compile("e.g. Mundra")).fill("Mundra")
                page.get_by_placeholder(re.compile("e.g. Maruti Manesar")).fill("Maruti Manesar")
                with page.expect_response(lambda x: "/routes?" in x.url, timeout=30_000) as info:
                    page.get_by_role("button", name=re.compile("Find routes")).click()
                routes = info.value.json()
                assert info.value.status == 200 and routes["route_count"] >= 3, routes
                expect(page.get_by_text(re.compile(r"\d+ routes · \d+ clear"))).to_be_visible(timeout=10_000)
                r.ok(f"Route finder: {routes['route_count']} routes Mundra -> Manesar")
                r.shot("routes")

                r.tab("Overview")
                expect(page.get_by_text(re.compile(r"India National Automotive Logistics Network: \d+ nodes"))).to_be_visible(timeout=20_000)
                r.ok("Control desk loaded the national network")
                expect(page.get_by_text("Observed port calls")).to_be_visible(timeout=60_000)
                r.ok("PortWatch port-activity chart rendered")

                print("\n-- Live feed sync --")
                body = r.wait_plan(lambda: page.get_by_role("button", name=re.compile(r"Sync feeds")).click(), "Live sync")
                expect(page.get_by_text(re.compile(r"Live sync: \d+ reports"))).to_be_visible(timeout=60_000)
                r.ok(f"Live sync planned {body['event_id']}")
                r.tour_and_approve("live")

                print("\n-- Operator-pasted report --")
                r.tab("Risk")
                page.get_by_placeholder(re.compile("Paste the headline")).fill(PASTED[0])
                page.get_by_placeholder(re.compile("Paste the report text")).fill(PASTED[1])
                body = r.wait_plan(lambda: page.get_by_role("button", name=re.compile("Ingest Signal")).click(), "Pasted report")
                ev = httpx.get(f"{base}/events/{body['event_id']}").json()
                assert ev["primary_entity_id"] == "PORT_MUNDRA", ev["primary_entity_id"]
                r.ok("Pasted report grounded to PORT_MUNDRA")
                r.tour_and_approve("pasted")

                banners = page.get_by_text(re.compile(r"^(Plan|Ingestion|Decision|Mitigation) error"))
                assert banners.count() == 0, "error banner visible"
            except Exception as exc:  # noqa: BLE001
                r.errors.append(f"step failed: {exc}")
                r.shot("failure")
            finally:
                browser.close()
    finally:
        server.terminate()
        server.wait(timeout=15)

    print("=" * 64)
    if r is None or r.errors:
        print(f"UI REHEARSAL FAILED ({len(r.errors) if r else 1} problems):")
        for e in (r.errors if r else []):
            print(" - " + e)
        return 1
    print(f"UI REHEARSAL PASSED: {len(r.steps)} checks, zero UI or backend errors")
    return 0


if __name__ == "__main__":
    sys.exit(main())
