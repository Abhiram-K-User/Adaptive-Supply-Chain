"""Gate G5 master runner: one command executes the full thesis evaluation.

Runs, in order: Suite S1, S2, S3, S4 (fault mutations), S6 (Michaung backtest), the nine
ablation studies and the full regression suite. It then writes LaTeX tables, pgfplots figures,
a combined JSON report and a Markdown sign-off summary.

    python scripts/run_all_benchmarks.py                 # full evaluation
    python scripts/run_all_benchmarks.py --quick         # reduced sizes for a smoke run
    docker run --rm --network none asci python scripts/run_all_benchmarks.py --output-dir /app/artifacts/gate_g5

Exit codes: 0 = every step executed and passed its own checks, 1 = at least one step failed,
2 = configuration error. Research targets that are missed are reported, but they do not fail the
run unless --strict-targets is given, because the thesis reports misses honestly.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
import traceback
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / "src"))
sys.path.insert(0, str(ROOT_DIR / "scripts"))

OPTIONS: dict[str, Any] = {"planner_cache_dir": "local_data/llm_planner_cache", "record_llm": False}
STEP_ORDER = ["S1", "S2", "S3", "S4", "S6", "ABLATIONS", "REGRESSION"]
TEX_SPECIAL = {"\\": r"\textbackslash{}", "&": r"\&", "%": r"\%", "$": r"\$", "#": r"\#", "_": r"\_",
               "{": r"\{", "}": r"\}", "~": r"\textasciitilde{}", "^": r"\textasciicircum{}"}


# ---------------------------------------------------------------------------------------------
# Step implementations. Each returns (exit_code, report_path or None, details dict).
# ---------------------------------------------------------------------------------------------

def _step_s1(out: Path, quick: bool) -> tuple[int, Path | None, dict[str, Any]]:
    import run_suite_s1

    report = out / "suite_s1_report.json"
    args = ["--scale", "both", "--output", str(report)]
    if not quick:
        args.append("--full-sweep")
    return run_suite_s1.run_cli(args), report, {}


def _step_s2(out: Path, quick: bool) -> tuple[int, Path | None, dict[str, Any]]:
    import run_suite_s2

    report = out / "suite_s2_report.json"
    args = ["--days", "7", "--cases", "3" if quick else "10", "--scale", "both", "--output", str(report)]
    return run_suite_s2.run_cli(args), report, {}


def _step_s3(out: Path, quick: bool) -> tuple[int, Path | None, dict[str, Any]]:
    from asci.benchmarks.common import write_report
    from asci.benchmarks.suite_s3 import SuiteS3Runner

    reports: dict[str, Any] = {}
    failures: list[str] = []
    for scale in ("v0_core", "v1_corridor"):
        rep = SuiteS3Runner().run_suite(scale)
        reports[scale] = rep
        failures.extend(f"{scale}: {f}" for f in rep["failures"])
        print(f"[S3 | {scale}] records={len(rep['records'])}, catch_rate={rep['catch_rate']:.1%}, "
              f"graph_contamination={rep['graph_contamination_rate']:.1%}, passed={rep['passed']}", flush=True)
    report = out / "suite_s3_report.json"
    write_report(report, {"suite": "S3", "passed": not failures, "failures": failures, "reports": reports})
    return int(bool(failures)), report, {}


def _run_pytest(paths: list[str], log: Path, summary: Path, suite: str) -> tuple[int, Path | None, dict[str, Any]]:
    from asci.benchmarks.common import write_report

    env = {**os.environ, "PYTHONPATH": os.pathsep.join(filter(None, [str(ROOT_DIR / "src"), os.environ.get("PYTHONPATH")]))}
    proc = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", *paths],
                          cwd=ROOT_DIR, capture_output=True, text=True, check=False, env=env)
    log.write_text(proc.stdout + proc.stderr, encoding="utf-8")
    tail = [line for line in proc.stdout.splitlines() if line.strip()][-1:] or [""]
    print(f"[{suite}] pytest exit={proc.returncode}: {tail[0]}", flush=True)
    write_report(summary, {"suite": suite, "passed": proc.returncode == 0, "paths": paths,
                           "exit_code": proc.returncode, "summary_line": tail[0], "log": log.name})
    return proc.returncode, summary, {"summary_line": tail[0]}


def _step_s4(out: Path, quick: bool) -> tuple[int, Path | None, dict[str, Any]]:
    return _run_pytest(["tests/unit/test_gate_g3_fault_mutations.py"], out / "suite_s4_pytest.log",
                       out / "suite_s4_report.json", "S4")


def _step_s6(out: Path, quick: bool) -> tuple[int, Path | None, dict[str, Any]]:
    import run_suite_s6

    report = out / "suite_s6_report.json"
    return run_suite_s6.run_cli(["--scale", "both", "--output", str(report)]), report, {}


def _planner_cache_ready(cache_dir: Path) -> bool:
    return cache_dir.is_dir() and any(cache_dir.glob("*.json"))


def _step_ablations(out: Path, quick: bool) -> tuple[int, Path | None, dict[str, Any]]:
    """Run all nine studies. Study 6 replays recorded real-LLM planner responses.

    Those recordings are not generated here: without them (or --record-llm and a provider key)
    Study 6 is reported as blocked instead of being simulated, and the gate does not pass.
    Quick mode shrinks the case count, which changes the planner prompts, so it skips Study 6.
    """
    import run_ablations

    from asci.benchmarks.common import write_report

    folder = out / "ablations"
    cache_dir = Path(OPTIONS["planner_cache_dir"])
    studies = [1, 2, 3, 4, 5, 7, 8, 9]
    blocked: list[str] = []
    if quick:
        blocked.append("Study 6 skipped in --quick mode (reduced cases change the recorded planner prompts)")
    elif OPTIONS["record_llm"] or _planner_cache_ready(cache_dir):
        studies.insert(5, 6)
    else:
        blocked.append(f"Study 6 blocked: no recorded LLM planner replays in {cache_dir}. Copy the team's "
                       "cache there (or pass --planner-cache-dir), or use --record-llm with a provider key.")
    for message in blocked:
        print(f"NOTE: {message}", flush=True)
    config_path = out / "ablation_config.json"
    config = {"planner_cache_dir": str(cache_dir)}
    write_report(config_path, config)
    args = ["--scale", "both", "--output-dir", str(folder), "--config", str(config_path),
            "--studies", ",".join(map(str, studies))]
    if quick:
        args += ["--cases", "3"]
    if OPTIONS["record_llm"] and not quick:
        args.append("--record-llm")
    code = run_ablations.main(args)
    if blocked and not quick:
        code = code or 1
    return code, folder / "manifest.json", {"blocked": blocked}


def _step_regression(out: Path, quick: bool) -> tuple[int, Path | None, dict[str, Any]]:
    return _run_pytest(["tests"], out / "regression_pytest.log", out / "regression_report.json", "REGRESSION")


STEPS: dict[str, tuple[str, Callable[[Path, bool], tuple[int, Path | None, dict[str, Any]]]]] = {
    "S1": ("Suite S1: single-event core benchmark", _step_s1),
    "S2": ("Suite S2: cascading multi-day timelines", _step_s2),
    "S3": ("Suite S3: adversarial robustness audit", _step_s3),
    "S4": ("Suite S4: plan fault mutation harness", _step_s4),
    "S6": ("Suite S6: Cyclone Michaung backtest", _step_s6),
    "ABLATIONS": ("Ablation studies 1-9", _step_ablations),
    "REGRESSION": ("Full regression suite (Gates G0-G4)", _step_regression),
}


# ---------------------------------------------------------------------------------------------
# LaTeX generation (no plotting dependency; figures use pgfplots in the thesis document).
# ---------------------------------------------------------------------------------------------

def tex(text: object) -> str:
    return "".join(TEX_SPECIAL.get(ch, ch) for ch in str(text))


def _number(value: Any) -> float | None:
    if isinstance(value, dict):
        value = value.get("mean")
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def _fmt(value: Any) -> str:
    if isinstance(value, dict):
        value = value.get("mean")
    if value is None:
        return "--"
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, (int, float)):
        return f"{value:.4g}"
    return tex(value)


def _summary_table(study: dict[str, Any]) -> str:
    summary = {v: m for v, m in study["summary"].items() if isinstance(m, dict)}
    metrics = sorted({k for m in summary.values() for k in m})
    lines = [
        r"\begin{table}[htbp]", r"\centering", r"\small",
        r"\resizebox{\textwidth}{!}{%",
        r"\begin{tabular}{l" + "r" * len(metrics) + "}", r"\toprule",
        "Variant & " + " & ".join(tex(m) for m in metrics) + r" \\", r"\midrule",
    ]
    for variant, values in summary.items():
        lines.append(tex(variant) + " & " + " & ".join(_fmt(values.get(m)) for m in metrics) + r" \\")
    lines += [r"\bottomrule", r"\end{tabular}}",
              rf"\caption{{Ablation study {study['study']} ({tex(study['network_scale'])}). Means; "
              r"95\% intervals are in the JSON report.}",
              rf"\label{{tab:study{study['study']}-{study['network_scale']}}}", r"\end{table}"]
    return "\n".join(lines) + "\n"


def _targets_table(studies: list[dict[str, Any]]) -> str:
    lines = [r"\begin{table}[htbp]", r"\centering", r"\begin{tabular}{rllc}", r"\toprule",
             r"Study & Scale & Target & Met \\", r"\midrule"]
    for study in studies:
        for name, met in (study.get("targets") or {}).items():
            lines.append(f"{study['study']} & {tex(study['network_scale'])} & {tex(name)} & {'yes' if met else 'no'} \\\\")
    lines += [r"\bottomrule", r"\end{tabular}",
              r"\caption{Research targets by study. A miss is a measured result, not an execution failure.}",
              r"\label{tab:targets}", r"\end{table}"]
    return "\n".join(lines) + "\n"


def _figure(study_no: int, per_scale: dict[str, dict[str, Any]]) -> str | None:
    """Grouped bar chart of the first metric present for every variant at every scale."""
    variants: list[str] = []
    for study in per_scale.values():
        for v, m in study["summary"].items():
            if isinstance(m, dict) and v not in variants:
                variants.append(v)
    candidates = None
    for study in per_scale.values():
        found = {k for v in variants for k, x in (study["summary"].get(v) or {}).items() if _number(x) is not None}
        candidates = found if candidates is None else candidates & found
    if not variants or not candidates:
        return None
    preferred = ("recall_at_k", "support_rate", "regret", "compute_savings", "cost", "mae", "error")
    metric = next((m for key in preferred for m in sorted(candidates) if key in m), sorted(candidates)[0])
    colours = ["blue!60", "orange!80", "green!50!black"]
    lines = [r"\begin{figure}[htbp]", r"\centering", r"\begin{tikzpicture}", r"\begin{axis}[ybar, width=0.9\textwidth, height=6cm,",
             "  xtick={" + ",".join(map(str, range(len(variants)))) + "},",
             "  xticklabels={" + ",".join(tex(v) for v in variants) + "}, x tick label style={rotate=30, anchor=east},",
             f"  ylabel={{{tex(metric)}}}, ymajorgrids, legend pos=outer north east, bar width=8pt, enlarge x limits=0.15]"]
    for i, (scale, study) in enumerate(per_scale.items()):
        points = " ".join(f"({j},{_number((study['summary'].get(v) or {}).get(metric)) or 0:.6g})" for j, v in enumerate(variants))
        lines += [rf"\addplot[fill={colours[i % len(colours)]}] coordinates {{{points}}};", rf"\addlegendentry{{{tex(scale)}}}"]
    lines += [r"\end{axis}", r"\end{tikzpicture}",
              rf"\caption{{Ablation study {study_no}: {tex(metric)} by variant.}}", rf"\label{{fig:study{study_no}}}", r"\end{figure}"]
    return "\n".join(lines) + "\n"


def generate_latex(manifest_path: Path, out: Path) -> list[str]:
    from asci.core.io import write_text

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    studies = manifest.get("studies", [])
    tables, figures = out / "latex" / "tables", out / "latex" / "figures"
    tables.mkdir(parents=True, exist_ok=True)
    figures.mkdir(parents=True, exist_ok=True)
    inputs: list[str] = []
    for study in sorted(studies, key=lambda s: (s["study"], s["network_scale"])):
        name = f"study_{study['study']}_{study['network_scale']}.tex"
        write_text(tables / name, _summary_table(study))
        inputs.append(f"tables/{name}")
    write_text(tables / "targets.tex", _targets_table(studies))
    by_study: dict[int, dict[str, dict[str, Any]]] = {}
    for study in studies:
        by_study.setdefault(study["study"], {})[study["network_scale"]] = study
    for number, per_scale in sorted(by_study.items()):
        figure = _figure(number, per_scale)
        if figure:
            write_text(figures / f"study_{number}.tex", figure)
            inputs.append(f"figures/study_{number}.tex")
    inputs.append("tables/targets.tex")
    preamble = "% Requires: \\usepackage{booktabs,graphicx,pgfplots} \\pgfplotsset{compat=1.17}\n"
    write_text(out / "latex" / "thesis_results.tex", preamble + "\n".join(f"\\input{{{p}}}" for p in inputs) + "\n")
    return inputs


# ---------------------------------------------------------------------------------------------
# Orchestration
# ---------------------------------------------------------------------------------------------

def _research_targets(manifest_path: Path) -> list[dict[str, Any]]:
    if not manifest_path.exists():
        return []
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    return [{"study": s["study"], "network_scale": s["network_scale"], "target": name, "met": bool(met)}
            for s in manifest.get("studies", []) for name, met in (s.get("targets") or {}).items()]


def _markdown(report: dict[str, Any]) -> str:
    rows = "\n".join(f"| {s['id']} | {s['title']} | {s['status'].upper()} | {s['duration_s']:.1f} |" for s in report["steps"])
    missed = [t for t in report["research_targets"] if not t["met"]]
    met = len(report["research_targets"]) - len(missed)
    miss_lines = "\n".join(f"- Study {t['study']} ({t['network_scale']}): {t['target']}" for t in missed) or "- None"
    return (f"# Gate G5 Report\n\nGenerated: {report['generated_at']}\n\n"
            f"**Execution gate: {'PASSED' if report['gate_g5_passed'] else 'FAILED'}**\n\n"
            f"| Step | Description | Status | Seconds |\n|---|---|---|---|\n{rows}\n\n"
            f"Research targets met: {met} of {len(report['research_targets'])}. Misses are reported results, "
            f"not execution failures.\n\nTargets not met:\n{miss_lines}\n\n"
            f"LaTeX tables and figures: `latex/thesis_results.tex`\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--output-dir", type=Path, default=Path("artifacts/gate_g5"))
    parser.add_argument("--quick", action="store_true", help="Reduced case counts; for smoke testing, not for thesis numbers")
    parser.add_argument("--skip", default="", help=f"Comma-separated steps to skip from: {','.join(STEP_ORDER)}")
    parser.add_argument("--strict-targets", action="store_true", help="Also fail when a research target is missed")
    parser.add_argument("--fail-fast", action="store_true", help="Stop at the first failing step")
    parser.add_argument("--planner-cache-dir", type=Path, default=Path(OPTIONS["planner_cache_dir"]),
                        help="Recorded real-LLM planner responses that Study 6 replays offline")
    parser.add_argument("--record-llm", action="store_true", help="Allow live provider calls for missing Study 6 replays")
    args = parser.parse_args(argv)
    OPTIONS.update(planner_cache_dir=str(args.planner_cache_dir.resolve()), record_llm=args.record_llm)

    skipped = {s.strip().upper() for s in args.skip.split(",") if s.strip()}
    if skipped - set(STEP_ORDER):
        print(f"Unknown step(s): {sorted(skipped - set(STEP_ORDER))}", file=sys.stderr)
        return 2

    from asci.benchmarks.common import write_report
    from asci.llm.client import load_local_dotenv

    load_local_dotenv()
    out: Path = args.output_dir.resolve()
    out.mkdir(parents=True, exist_ok=True)
    results: list[dict[str, Any]] = []

    for step_id in STEP_ORDER:
        title, func = STEPS[step_id]
        if step_id in skipped:
            results.append({"id": step_id, "title": title, "status": "skipped", "exit_code": None, "duration_s": 0.0, "report": None})
            continue
        print(f"\n=== {step_id}: {title} ===", flush=True)
        started = time.perf_counter()
        try:
            code, report_path, details = func(out, args.quick)
            status = "passed" if code == 0 else "failed"
        except Exception as exc:  # noqa: BLE001 - one broken step must not hide the others
            traceback.print_exc()
            code, report_path, details, status = -1, None, {"error": f"{type(exc).__name__}: {exc}"}, "error"
        results.append({"id": step_id, "title": title, "status": status, "exit_code": code,
                        "duration_s": time.perf_counter() - started,
                        "report": report_path.relative_to(out).as_posix() if report_path and report_path.exists() else None,
                        **details})
        print(f"=== {step_id}: {status.upper()} ({results[-1]['duration_s']:.1f}s) ===", flush=True)
        if status != "passed" and args.fail_fast:
            break

    manifest_path = out / "ablations" / "manifest.json"
    latex_inputs: list[str] = []
    ablation_ran = any(r["id"] == "ABLATIONS" and r["status"] in ("passed", "failed") for r in results)
    if ablation_ran and manifest_path.exists():
        try:
            latex_inputs = generate_latex(manifest_path, out)
            print(f"Wrote {len(latex_inputs)} LaTeX inputs to {out / 'latex'}", flush=True)
        except (OSError, KeyError, ValueError) as exc:
            print(f"LaTeX generation failed: {exc}", file=sys.stderr)
            results.append({"id": "LATEX", "title": "LaTeX generation", "status": "failed", "exit_code": 1,
                            "duration_s": 0.0, "report": None, "error": str(exc)})

    targets = _research_targets(manifest_path)
    failed = [r for r in results if r["status"] in ("failed", "error")]
    strict_failures = [t for t in targets if not t["met"]] if args.strict_targets else []
    report = {"generated_at": datetime.now(UTC).isoformat(), "quick": args.quick,
              "gate_g5_passed": not failed and not strict_failures and not skipped,
              "skipped_steps": sorted(skipped), "steps": results, "research_targets": targets,
              "latex_inputs": latex_inputs}
    write_report(out / "gate_g5_report.json", report)
    (out / "GATE_G5.md").write_text(_markdown(report), encoding="utf-8")
    print(f"\nGate G5: {'PASSED' if report['gate_g5_passed'] else 'NOT PASSED'}; report: {out / 'GATE_G5.md'}")
    return 0 if not failed and not strict_failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
