import { useState } from "react";
import {
  BookOpen,
  CheckCircle2,
  Download,
  FileSpreadsheet,
  FileText,
  GitCommitHorizontal,
  Loader2,
  ShieldCheck,
} from "lucide-react";
import { asciApi } from "../api/client";
import { EvidenceView } from "./EvidenceView";
import { EvaluationResults } from "./EvaluationResults";
import { TraceView } from "./TraceView";
import { KpiCard } from "./common/KpiCard";
import { buildEnrichedPlanCsv, triggerBlobDownload } from "../utils/exportPlan";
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
  const [exportingWorkbook, setExportingWorkbook] = useState(false);

  const plan = planResponse?.plan ?? null;
  const dash = planResponse?.dashboard ?? null;
  const briefing = dash?.executive_briefing ?? null;
  const evidence = dash?.evidence_provenance ?? [];

  const handleExportCsv = () => {
    if (!planResponse?.plan?.allocations) return;
    const csv = buildEnrichedPlanCsv(planResponse, entities, dataSources);
    if (!csv) return;
    triggerBlobDownload(
      new Blob([csv], { type: "text/csv;charset=utf-8;" }),
      `asci_mitigation_plan_${planResponse.plan.plan_id || "export"}.csv`
    );
  };

  const handleExportWorkbook = async () => {
    setExportingWorkbook(true);
    try {
      const { blob, filename } = await asciApi.downloadWorkbook(
        plan?.plan_id ?? null,
        planResponse?.session_id ?? null
      );
      triggerBlobDownload(blob, filename);
    } finally {
      setExportingWorkbook(false);
    }
  };

  return (
    <div className="space-y-4">
      {/* Navigation Sub-Tabs & CSV Export */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-paper-line pb-2">
        <button
          type="button"
          onClick={() => setSubTab("summary")}
          className={`flex items-center gap-1.5 rounded-xl px-3.5 py-2 text-xs font-semibold transition ${
            subTab === "summary"
              ? "bg-ink-primary text-white shadow-xs dark:bg-accent-cyan dark:text-ink-primary"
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
              ? "bg-ink-primary text-white shadow-xs dark:bg-accent-cyan dark:text-ink-primary"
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
              ? "bg-ink-primary text-white shadow-xs dark:bg-accent-cyan dark:text-ink-primary"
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
              ? "bg-olive-600 text-paper-card shadow-xs"
              : "text-ink-muted hover:text-ink-primary hover:bg-paper-card"
          }`}
        >
          <CheckCircle2 className="h-3.5 w-3.5" />
          <span>Model &amp; Solver Benchmarks</span>
        </button>

        <div className="ml-auto flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => void handleExportWorkbook()}
            disabled={exportingWorkbook}
            className="btn-lime inline-flex items-center gap-1.5 !py-1.5 text-xs font-semibold disabled:opacity-50"
            title="Download 6-sheet Excel report: Executive Summary, Route Allocations, Disruptions Log, Decisions Summary, Plant Risk & L1-L3 Checks, RAG Trace"
          >
            {exportingWorkbook ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <Download className="h-3.5 w-3.5" />
            )}
            <span>Export Excel (.xlsx)</span>
          </button>

          <button
            type="button"
            onClick={handleExportCsv}
            disabled={!plan}
            className="inline-flex items-center gap-1.5 rounded-full border border-paper-line bg-paper-card px-3 py-1.5 text-xs font-semibold text-ink-primary hover:bg-paper-hover disabled:opacity-50 transition"
          >
            <FileSpreadsheet className="h-3.5 w-3.5 text-moss" />
            <span>Export Plan CSV</span>
          </button>
        </div>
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
            <div className="card p-5 space-y-3">
              <div className="border-b border-paper-line pb-2.5">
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
          <div className="card p-5 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-paper-line pb-3">
              <div>
                <h3 className="text-sm font-semibold text-ink-primary">
                  Executive Operational Briefing
                </h3>
                <p className="text-xs text-ink-secondary">
                  Synthesized intelligence from Stage E multi-agent RAG reasoning
                </p>
              </div>

              {briefing && (
                <div className="flex flex-wrap items-center gap-1.5">
                  <span
                    className={`rounded-full px-2.5 py-0.5 text-[10px] font-bold uppercase ${
                      briefing.mode === "live_llm"
                        ? "bg-moss-soft text-moss"
                        : "bg-paper-elevated text-ink-secondary"
                    }`}
                  >
                    {briefing.mode === "live_llm"
                      ? `Live LLM (${briefing.provider})`
                      : "Deterministic Grounded"}
                  </span>
                  {briefing.entailment_backend && (
                    <span className="rounded-full border border-moss/30 bg-moss-soft px-2.5 py-0.5 font-mono text-[10px] font-medium text-moss">
                      NLI: {briefing.entailment_backend}
                    </span>
                  )}
                  {briefing.claim_support_rate !== undefined && (
                    <span
                      className={`rounded-full border px-2.5 py-0.5 font-mono text-[10px] font-medium ${
                        briefing.claim_support_rate >= 0.7
                          ? "border-moss/30 bg-moss-soft text-moss"
                          : "border-ochre/30 bg-ochre-soft text-ochre"
                      }`}
                    >
                      {Math.round(briefing.claim_support_rate * 100)}% grounded
                      {briefing.rejected_claims?.length
                        ? ` · ${briefing.rejected_claims.length} flagged`
                        : ""}
                    </span>
                  )}
                </div>
              )}
            </div>

            {briefing ? (
              <div className="space-y-3.5">
                <div className="rounded-xl border border-olive-600/25 bg-lime-soft/50 p-3.5">
                  <div className="text-xs font-semibold text-olive-600">
                    {briefing.headline}
                  </div>
                  <p className="mt-1 text-xs leading-relaxed text-ink-secondary">
                    {briefing.executive_summary}
                  </p>
                </div>

                {briefing.key_actions.length > 0 && (
                  <div>
                    <h4 className="mb-2 text-[11px] font-semibold uppercase tracking-wider text-ink-muted">
                      Recommended Immediate Operational Actions
                    </h4>
                    <ul className="space-y-2 text-xs text-ink-primary">
                      {briefing.key_actions.map((act, i) => (
                        <li key={i} className="flex items-start gap-2">
                          <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-moss" />
                          <span>{act}</span>
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
              </div>
            ) : (
              <div className="py-6 text-center text-xs text-ink-muted">
                Run a scenario optimization to generate a complete executive briefing.
              </div>
            )}
          </div>
        </div>
      )}

      {/* 4. Sub-tab 2: Evidence Search */}
      {subTab === "evidence" && (
        <div className="card p-4">
          <EvidenceView sessionEvidence={evidence} />
        </div>
      )}

      {/* 5. Sub-tab 3: Execution Trace */}
      {subTab === "traces" && (
        <div className="card p-4">
          <TraceView planResponse={planResponse} />
        </div>
      )}

      {subTab === "benchmarks" && <EvaluationResults />}
    </div>
  );
}
