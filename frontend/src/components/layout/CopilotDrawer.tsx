import { useEffect, useRef, useState } from "react";
import {
  CheckCircle2,
  AlertTriangle,
  XCircle,
  Sparkles,
  Send,
  X,
  ShieldCheck,
  Loader2,
  BookOpen,
} from "lucide-react";
import { asciApi } from "../../api/client";
import type { CopilotAskResponse } from "../../types/asci";

interface CopilotDrawerProps {
  open: boolean;
  onClose: () => void;
  activePlanId?: string | null;
  llmProvider?: string | null;
}

const QUICK_PROMPTS = [
  "Why did the active plan shift freight onto intermodal rail?",
  "Which OEM assembly plant has the tightest inventory cover right now?",
  "Summarize the active disruptions and PortWatch AIS anomalies.",
  "What is the total cost and unmet demand of the verified plan?",
];

export function CopilotDrawer({
  open,
  onClose,
  activePlanId,
  llmProvider,
}: CopilotDrawerProps) {
  const [question, setQuestion] = useState("");
  const [pendingQuestion, setPendingQuestion] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [history, setHistory] = useState<CopilotAskResponse[]>([]);
  const bottomRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [history, loading, error]);

  if (!open) return null;

  const submitQuestion = async (rawQ: string) => {
    const q = rawQ.trim();
    if (!q || loading) return;
    setLoading(true);
    setPendingQuestion(q);
    setError(null);
    setQuestion("");
    try {
      const res = await asciApi.askCopilot({
        question: q,
        enable_llm: true,
        llm_provider: llmProvider && llmProvider !== "auto" ? llmProvider : undefined,
        plan_id: activePlanId ?? undefined,
      });
      setHistory((prev) => [...prev, res]);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Copilot request failed");
    } finally {
      setLoading(false);
      setPendingQuestion(null);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-black/25 backdrop-blur-[1px]">
      <div
        role="dialog"
        aria-label="Ask ASCI Corridor Copilot"
        className="flex h-full w-full max-w-xl flex-col border-l border-paper-line bg-white shadow-2xl"
      >
        {/* Header */}
        <div className="flex items-center justify-between border-b border-paper-line px-5 py-4">
          <div className="flex items-center gap-2.5">
            <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-emerald-50 text-emerald-700 border border-emerald-200">
              <Sparkles className="h-4 w-4" />
            </div>
            <div>
              <h2 className="text-[15px] font-semibold text-ink-primary">
                Ask ASCI Copilot
              </h2>
              <p className="text-[11px] text-ink-muted">
                FAISS RAG + Groq LLM · Every sentence verified by DeBERTa-v3 NLI
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="flex h-8 w-8 items-center justify-center rounded-full text-ink-secondary hover:bg-paper-hover hover:text-ink-primary"
            aria-label="Close Copilot"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Body */}
        <div className="flex-1 overflow-y-auto px-5 py-4 space-y-4">
          {/* Quick-prompt chips */}
          <div>
            <div className="mb-2 text-[10px] font-semibold uppercase tracking-wider text-ink-muted">
              Grounded Corridor Questions
            </div>
            <div className="flex flex-wrap gap-1.5">
              {QUICK_PROMPTS.map((p) => (
                <button
                  key={p}
                  type="button"
                  disabled={loading}
                  onClick={() => submitQuestion(p)}
                  className="rounded-lg border border-paper-line bg-paper-sunk/60 px-2.5 py-1.5 text-left text-[11px] text-ink-secondary transition-colors hover:border-emerald-300 hover:bg-emerald-50/50 hover:text-ink-primary disabled:opacity-50"
                >
                  {p}
                </button>
              ))}
            </div>
          </div>

          {history.length === 0 && !loading && (
            <div className="rounded-xl border border-dashed border-paper-line bg-paper-sunk/40 p-5 text-center">
              <ShieldCheck className="mx-auto mb-2 h-6 w-6 text-emerald-600" />
              <p className="text-xs font-medium text-ink-primary">
                Zero-Hallucination Control Tower Q&amp;A
              </p>
              <p className="mt-1 text-[11px] leading-relaxed text-ink-muted">
                Ask about active disruptions, OR-Tools/HiGHS allocations, OEM plant cover, or PortWatch anomalies. Every claim is independently scored by{" "}
                <span className="font-mono">nli-deberta-v3-small</span>.
              </p>
            </div>
          )}

          {history.map((item, idx) => {
            const pct = Math.round(item.grounded_ratio * 100);
            const highTrust = pct >= 80;
            return (
              <div
                key={`${item.question}-${idx}`}
                className="rounded-xl border border-paper-line bg-white shadow-sm overflow-hidden"
              >
                {/* Question */}
                <div className="border-b border-paper-line bg-paper-sunk/50 px-4 py-2.5">
                  <div className="text-[10px] font-semibold uppercase tracking-wider text-ink-muted">
                    Operator Query
                  </div>
                  <p className="mt-0.5 text-xs font-medium text-ink-primary">
                    {item.question}
                  </p>
                </div>

                {/* Answer + NLI summary pill */}
                <div className="p-4 space-y-3">
                  <p className="text-[13px] leading-relaxed text-ink-primary">
                    {item.answer}
                  </p>

                  <div className="flex flex-wrap items-center gap-2 text-[10px] font-mono">
                    <span
                      className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 font-semibold ${
                        highTrust
                          ? "bg-emerald-50 text-emerald-700 border border-emerald-200"
                          : "bg-amber-50 text-amber-800 border border-amber-200"
                      }`}
                    >
                      <ShieldCheck className="h-3 w-3" />
                      NLI Grounded: {pct}%
                    </span>
                    <span className="rounded-full border border-paper-line bg-paper-sunk px-2 py-0.5 text-ink-secondary">
                      {item.provider} · {item.model}
                    </span>
                    <span className="rounded-full border border-paper-line bg-paper-sunk px-2 py-0.5 text-ink-muted">
                      {item.entailment_backend}
                    </span>
                    <span className="ml-auto text-ink-muted">{item.latency_ms} ms</span>
                  </div>

                  {/* Claim-level DeBERTa-v3 NLI breakdown */}
                  {item.claims.length > 0 && (
                    <div className="rounded-lg border border-paper-line bg-paper-sunk/40 p-3 space-y-2">
                      <div className="text-[10px] font-semibold uppercase tracking-wider text-ink-muted">
                        Claim-Level NLI Entailment Audit ({item.claims.length} sentences)
                      </div>
                      {item.claims.map((c, ci) => {
                        const badge =
                          c.verdict === "ENTAILED"
                            ? {
                                cls: "bg-emerald-100 text-emerald-800",
                                icon: <CheckCircle2 className="h-3 w-3 shrink-0 text-emerald-600" />,
                              }
                            : c.verdict === "CONTRADICTED"
                            ? {
                                cls: "bg-red-100 text-red-800",
                                icon: <XCircle className="h-3 w-3 shrink-0 text-red-600" />,
                              }
                            : {
                                cls: "bg-amber-100 text-amber-800",
                                icon: <AlertTriangle className="h-3 w-3 shrink-0 text-amber-600" />,
                              };
                        return (
                          <div
                            key={ci}
                            className="flex items-start gap-2 rounded-md bg-white px-2.5 py-2 border border-paper-line/80 text-[11px]"
                          >
                            <div className="mt-0.5">{badge.icon}</div>
                            <div className="min-w-0 flex-1">
                              <p className="text-ink-primary leading-snug">{c.claim}</p>
                              <div className="mt-1 flex flex-wrap items-center gap-1.5 font-mono text-[10px]">
                                <span className={`rounded px-1.5 py-0.5 font-semibold ${badge.cls}`}>
                                  {c.verdict} ({Math.round(c.entailment_score * 100)}%)
                                </span>
                                {c.cited_ids.map((cid) => (
                                  <span
                                    key={cid}
                                    className="rounded bg-blue-50 px-1.5 py-0.5 text-blue-700"
                                  >
                                    [{cid}]
                                  </span>
                                ))}
                              </div>
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  )}

                  {/* Retrieved FAISS Evidence */}
                  {item.citations.length > 0 && (
                    <details className="rounded-lg border border-paper-line bg-white px-3 py-2 text-[11px]">
                      <summary className="flex cursor-pointer items-center gap-1.5 font-medium text-ink-secondary">
                        <BookOpen className="h-3.5 w-3.5" />
                        Retrieved FAISS Evidence ({item.citations.length} snippets)
                      </summary>
                      <div className="mt-2 space-y-1.5">
                        {item.citations.map((cit) => (
                          <div
                            key={cit.citation_id}
                            className="rounded border border-paper-line/70 bg-paper-sunk/40 p-2"
                          >
                            <div className="flex items-center justify-between font-mono text-[10px]">
                              <span className="font-semibold text-blue-700">[{cit.citation_id}]</span>
                              <span className="text-ink-muted">
                                {cit.source} · {cit.trust_tier}
                              </span>
                            </div>
                            <p className="mt-0.5 text-[11px] text-ink-secondary">{cit.snippet}</p>
                          </div>
                        ))}
                      </div>
                    </details>
                  )}
                </div>
              </div>
            );
          })}

          {loading && (
            <div className="rounded-xl border border-emerald-200 bg-emerald-50/60 overflow-hidden">
              {pendingQuestion && (
                <div className="border-b border-emerald-200/70 bg-white/70 px-4 py-2">
                  <div className="text-[10px] font-semibold uppercase tracking-wider text-ink-muted">
                    Operator Query
                  </div>
                  <p className="mt-0.5 text-xs font-medium text-ink-primary">{pendingQuestion}</p>
                </div>
              )}
              <div className="flex items-center gap-2.5 px-4 py-3 text-xs text-emerald-800">
                <Loader2 className="h-4 w-4 shrink-0 animate-spin" />
                <span>
                  Retrieving live FAISS evidence, generating grounded answer, and running DeBERTa-v3 NLI entailment check…
                </span>
              </div>
            </div>
          )}

          {error && (
            <div className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700">
              {error}
            </div>
          )}

          <div ref={bottomRef} />
        </div>

        {/* Input Form */}
        <form
          onSubmit={(e) => {
            e.preventDefault();
            submitQuestion(question);
          }}
          className="border-t border-paper-line bg-paper-sunk/30 p-4"
        >
          <div className="flex items-center gap-2">
            <input
              type="text"
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
              placeholder="Ask about rail shifts, plant line-stop risk, or port alerts…"
              className="flex-1 rounded-full border border-paper-line bg-white px-4 py-2 text-xs text-ink-primary placeholder:text-ink-muted focus:border-emerald-500 focus:outline-none"
              disabled={loading}
            />
            <button
              type="submit"
              disabled={loading || !question.trim()}
              className="inline-flex h-9 items-center gap-1.5 rounded-full bg-ink-primary px-4 text-xs font-medium text-white transition-colors hover:bg-emerald-700 disabled:opacity-40"
            >
              <Send className="h-3.5 w-3.5" />
              Ask
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
