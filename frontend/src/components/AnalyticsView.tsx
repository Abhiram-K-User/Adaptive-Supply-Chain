import { useState } from "react";
import {
  BarChart3,
  BookOpen,
  CheckCircle2,
  FileSpreadsheet,
  FileText,
  GitCommitHorizontal,
  Printer,
  ShieldCheck,
} from "lucide-react";
import { EvidenceView } from "./EvidenceView";
import { EvaluationResults } from "./EvaluationResults";
import { TraceView } from "./TraceView";
import { KpiCard } from "./common/KpiCard";
import type { CanonicalEntity, DataSourcesResponse, PlanResponse } from "../types/asci";

interface AnalyticsViewProps {
  entities: CanonicalEntity[];
  planResponse: PlanResponse | null;
  dataSources?: DataSourcesResponse | null;
}

export function AnalyticsView({
  entities,
  planResponse,
  dataSources = null,
}: AnalyticsViewProps) {
  const [subTab, setSubTab] = useState<"summary" | "traces" | "evidence" | "benchmarks">(
    "summary"
  );

  const plan = planResponse?.plan ?? null;
  const dash = planResponse?.dashboard ?? null;
  const briefing = dash?.executive_briefing ?? null;
  const evidence = dash?.evidence_provenance ?? [];

  const handleExportCsv = () => {
    if (!plan?.allocations) return;
    const headers = "origin_id,destination_id,commodity,mode,flow_teu,unit_cost,total_cost\n";
    const rows = plan.allocations
      .map(
        (a) =>
          `"${a.origin_id}","${a.destination_id}","${a.commodity}","${a.mode}",${a.flow_teu},${a.unit_cost},${a.total_cost}`
      )
      .join("\n");
    const blob = new Blob([headers + rows], { type: "text/csv" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `asci_mitigation_plan_${plan.plan_id || "export"}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const handlePrintReport = () => {
    window.print();
  };

  return (
    <div className="space-y-4">
      {/* 1. Top Controls & Export Bar */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-md border border-light-border bg-white p-4 shadow-sm dark:border-dark-border dark:bg-dark-card dark:shadow-dark-card">
        <div className="flex items-center gap-3">
          <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-teal-50 text-teal-700 border border-teal-200 dark:bg-teal-950/60 dark:text-accent-cyan dark:border-teal-900/50">
            <BarChart3 className="h-5 w-5" />
          </div>
          <div>
            <h2 className="text-xs font-bold uppercase tracking-wider text-light-text-primary dark:text-dark-text-primary">
              Supply Chain Intelligence Analytics &amp; Audit
            </h2>
            <p className="text-[11px] text-light-text-secondary dark:text-dark-text-secondary">
              Evidence citations, operator execution traces &amp; reproducible benchmarks
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={handleExportCsv}
            disabled={!plan}
            className="inline-flex items-center gap-1.5 rounded-xl border border-light-border bg-white px-3 py-1.5 text-xs font-semibold text-light-text-primary hover:bg-light-surface-subtle disabled:opacity-50 transition shadow-xs dark:border-dark-border dark:bg-dark-surface dark:text-dark-text-primary dark:hover:bg-dark-hover"
          >
            <FileSpreadsheet className="h-3.5 w-3.5 text-emerald-600 dark:text-emerald-400" />
            <span>Export CSV</span>
          </button>

          <button
            type="button"
            onClick={handlePrintReport}
            className="inline-flex items-center gap-1.5 rounded-xl border border-light-border bg-white px-3 py-1.5 text-xs font-semibold text-light-text-primary hover:bg-light-surface-subtle transition shadow-xs dark:border-dark-border dark:bg-dark-surface dark:text-dark-text-primary dark:hover:bg-dark-hover"
          >
            <Printer className="h-3.5 w-3.5 text-light-text-muted dark:text-dark-text-muted" />
            <span>Print Executive Brief</span>
          </button>
        </div>
      </div>

      {/* 2. Navigation Sub-Tabs */}
      <div className="flex flex-wrap gap-2 border-b border-light-border dark:border-dark-border pb-1">
        <button
          type="button"
          onClick={() => setSubTab("summary")}
          className={`flex items-center gap-1.5 rounded-xl px-3.5 py-2 text-xs font-semibold transition ${
            subTab === "summary"
              ? "bg-[#1B1B18] text-white shadow-xs dark:bg-accent-cyan dark:text-[#1B1B18]"
              : "text-light-text-muted hover:text-light-text-primary hover:bg-white dark:text-dark-text-muted dark:hover:text-dark-text-primary dark:hover:bg-dark-card"
          }`}
        >
          <FileText className="h-3.5 w-3.5" />
          <span>Executive Summary &amp; Economics</span>
        </button>

        <button
          type="button"
          onClick={() => setSubTab("evidence")}
          className={`flex items-center gap-1.5 rounded-xl px-3.5 py-2 text-xs font-semibold transition ${
            subTab === "evidence"
              ? "bg-[#1B1B18] text-white shadow-xs dark:bg-accent-cyan dark:text-[#1B1B18]"
              : "text-light-text-muted hover:text-light-text-primary hover:bg-white dark:text-dark-text-muted dark:hover:text-dark-text-primary dark:hover:bg-dark-card"
          }`}
        >
          <BookOpen className="h-3.5 w-3.5" />
          <span>Evidence &amp; Playbooks Vector Search</span>
        </button>

        <button
          type="button"
          onClick={() => setSubTab("traces")}
          className={`flex items-center gap-1.5 rounded-xl px-3.5 py-2 text-xs font-semibold transition ${
            subTab === "traces"
              ? "bg-[#1B1B18] text-white shadow-xs dark:bg-accent-cyan dark:text-[#1B1B18]"
              : "text-light-text-muted hover:text-light-text-primary hover:bg-white dark:text-dark-text-muted dark:hover:text-dark-text-primary dark:hover:bg-dark-card"
          }`}
        >
          <GitCommitHorizontal className="h-3.5 w-3.5" />
          <span>Operator Execution Audit Trace</span>
        </button>

        <button
          type="button"
          onClick={() => setSubTab("benchmarks")}
          className={`flex items-center gap-1.5 rounded-xl px-3.5 py-2 text-xs font-semibold transition ${
            subTab === "benchmarks"
              ? "bg-blue-600 text-white shadow-xs dark:bg-blue-600 dark:text-white"
              : "text-light-text-muted hover:text-light-text-primary hover:bg-white dark:text-dark-text-muted dark:hover:text-dark-text-primary dark:hover:bg-dark-card"
          }`}
        >
          <CheckCircle2 className="h-3.5 w-3.5" />
          <span>Phase 8 Benchmark Results</span>
        </button>
      </div>

      {/* 3. Sub-tab 1: Executive Summary & Economics */}
      {subTab === "summary" && (
        <div className="space-y-4">
          <div className="grid grid-cols-2 gap-3.5 sm:grid-cols-4">
            <KpiCard
              title="Network Scale"
              value={`${entities.length} Nodes`}
              comparison={dataSources?.network_scale === "v2_india" ? "Built from public data" : "Benchmark topology"}
              status="info"
              trend="neutral"
              subtitle={dataSources?.built_at ? `Built ${dataSources.built_at.slice(0, 10)}` : "—"}
            />

            <KpiCard
              title="Controller Compute"
              value={planResponse ? planResponse.compute_cost.toFixed(3) : "—"}
              comparison={planResponse ? `${planResponse.step_count} operator steps` : "No plan yet"}
              status="info"
              trend="neutral"
              subtitle="Stage C operator cost units"
            />

            <KpiCard
              title="Cited Sources"
              value={Object.keys(dataSources?.citations ?? {}).length || "—"}
              comparison={`${Object.keys(dataSources?.model_parameters ?? {}).length} model parameters`}
              status="info"
              trend="neutral"
              subtitle="Behind network capacities and costs"
            />

            <KpiCard
              title="Plan Citations"
              value={planResponse ? evidence.length : "—"}
              comparison={briefing ? (briefing.citation_verified ? "Citation check passed" : "Citations not verified") : "No briefing yet"}
              status={!briefing ? "neutral" : briefing.citation_verified ? "healthy" : "warning"}
              trend="neutral"
              subtitle="Live reports indexed as evidence"
            />
          </div>

          {/* Data provenance: every published figure and every model parameter behind the network */}
          {dataSources && Object.keys(dataSources.citations).length > 0 && (
            <div className="rounded-md border border-light-border bg-white p-5 shadow-sm dark:border-dark-border dark:bg-dark-card space-y-3">
              <div className="border-b border-light-border pb-2.5 dark:border-dark-border">
                <h3 className="text-sm font-bold">Data sources</h3>
                <p className="text-xs text-ink-muted">
                  Network facts come from these sources. Model parameters are explicit assumptions where no
                  public measurement exists.
                  {dataSources.fx ? ` Costs in USD at ECB rate ₹${dataSources.fx.usd_inr}/USD (${dataSources.fx.date}).` : ""}
                </p>
              </div>
              <ul className="grid grid-cols-1 gap-1.5 text-[12px] md:grid-cols-2">
                {Object.entries(dataSources.citations).map(([key, c]) => (
                  <li key={key} className="truncate">
                    <a href={c.url} target="_blank" rel="noreferrer" className="underline" title={c.title}>
                      {c.title}
                    </a>
                  </li>
                ))}
              </ul>
              <div className="pt-2">
                <div className="eyebrow mb-1.5">Model parameters (assumptions)</div>
                <table className="w-full text-left text-[12px]">
                  <tbody className="divide-y divide-light-border dark:divide-dark-border">
                    {Object.entries(dataSources.model_parameters).map(([key, p]) => (
                      <tr key={key}>
                        <td className="py-1.5 pr-3 font-mono">{key}</td>
                        <td className="py-1.5 pr-3 font-mono">{p.value}</td>
                        <td className="py-1.5 text-ink-muted">
                          {p.unit}. {p.basis}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          {/* Executive Briefing Card */}
          <div className="rounded-md border border-light-border bg-white p-5 shadow-sm dark:border-dark-border dark:bg-dark-card dark:shadow-dark-card space-y-4">
            <div className="flex items-center justify-between border-b border-light-border dark:border-dark-border pb-3">
              <div>
                <h3 className="text-sm font-bold text-light-text-primary dark:text-dark-text-primary">
                  Executive Operational Briefing
                </h3>
                <p className="text-xs text-light-text-secondary dark:text-dark-text-secondary">
                  Synthesized intelligence from Stage E multi-agent RAG reasoning
                </p>
              </div>

              {briefing && (
                <span
                  className={`rounded-full px-2.5 py-0.5 text-[10px] font-bold uppercase ${
                    briefing.mode === "live_llm"
                      ? "bg-emerald-100 text-emerald-800 dark:bg-emerald-950/60 dark:text-emerald-400"
                      : "bg-slate-100 text-slate-800 dark:bg-slate-800 dark:text-slate-300"
                  }`}
                >
                  {briefing.mode === "live_llm"
                    ? `Live LLM (${briefing.provider})`
                    : "Deterministic Grounded"}
                </span>
              )}
            </div>

            {briefing ? (
              <div className="space-y-3.5">
                <div className="rounded-xl border border-teal-200 bg-teal-50/40 p-3.5 dark:border-teal-900/60 dark:bg-teal-950/40">
                  <div className="text-xs font-bold text-teal-900 dark:text-accent-cyan">
                    {briefing.headline}
                  </div>
                  <p className="mt-1 text-xs text-light-text-secondary dark:text-dark-text-secondary leading-relaxed">
                    {briefing.executive_summary}
                  </p>
                </div>

                {briefing.key_actions.length > 0 && (
                  <div>
                    <h4 className="text-[11px] font-bold uppercase tracking-wider text-light-text-muted dark:text-dark-text-muted mb-2">
                      Recommended Immediate Operational Actions
                    </h4>
                    <ul className="space-y-2 text-xs text-light-text-primary dark:text-dark-text-primary">
                      {briefing.key_actions.map((act, i) => (
                        <li key={i} className="flex items-start gap-2">
                          <CheckCircle2 className="h-4 w-4 shrink-0 text-teal-600 dark:text-accent-cyan mt-0.5" />
                          <span>{act}</span>
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
              </div>
            ) : (
              <div className="py-6 text-center text-xs text-light-text-muted dark:text-dark-text-muted">
                Run a scenario optimization to generate a complete executive briefing.
              </div>
            )}
          </div>
        </div>
      )}

      {/* 4. Sub-tab 2: Evidence Search */}
      {subTab === "evidence" && (
        <div className="rounded-md border border-light-border bg-white p-4 shadow-sm dark:border-dark-border dark:bg-dark-card dark:shadow-dark-card">
          <EvidenceView sessionEvidence={evidence} />
        </div>
      )}

      {/* 5. Sub-tab 3: Execution Trace */}
      {subTab === "traces" && (
        <div className="rounded-md border border-light-border bg-white p-4 shadow-sm dark:border-dark-border dark:bg-dark-card dark:shadow-dark-card">
          <TraceView planResponse={planResponse} />
        </div>
      )}

      {subTab === "benchmarks" && <EvaluationResults />}
    </div>
  );
}
