import { Check, X } from "lucide-react";
import type { PipelineStatus, PlanResponse } from "../../types/asci";

type StepState = "done" | "running" | "pending" | "failed" | "warn";

const RANK: Record<PipelineStatus, number> = {
  INITIALIZED: 0,
  PERCEIVED: 1,
  ANALYZED: 2,
  PLANNED: 3,
  VERIFIED: 4,
  COMPLETED: 5,
  ESCALATED: 4,
  FAILED: 0,
};

interface Step {
  key: string;
  stage: string;
  label: string;
  caption: string;
  state: StepState;
}

function buildSteps(res: PlanResponse | null, busy: boolean): Step[] {
  const rank = res ? RANK[res.status] ?? 0 : -1;
  const dash = res?.dashboard ?? null;
  const plan = res?.plan ?? null;
  const verif = res?.verification ?? null;
  const briefing = dash?.executive_briefing ?? null;
  const hitNodes = (dash?.geospatial_network?.nodes ?? []).filter((n) => n.data.status !== "NORMAL").length;

  const steps: Omit<Step, "state">[] = [
    { key: "intake", stage: "A", label: "Intake", caption: dash?.event_summary?.primary_entity_id ?? (res ? "event received" : "no event") },
    { key: "graph", stage: "B", label: "Graph", caption: dash ? `${hitNodes} nodes affected` : "impact subgraph" },
    { key: "control", stage: "C", label: "Control", caption: res && res.step_count > 0 ? `${res.step_count} operators` : "evidence loop" },
    {
      key: "optimise",
      stage: "D",
      label: "Optimise",
      caption: plan ? `${plan.allocations.length} routes · ${plan.unmet_demand_teu.toFixed(0)} TEU short` : "dual solver",
    },
    { key: "verify", stage: "D", label: "Verify", caption: verif ? `${verif.overall_verdict.toLowerCase()} · L1–L3` : "L1–L3 checks" },
    {
      key: "brief",
      stage: "E",
      label: "Brief",
      caption: briefing ? `${briefing.cited_ids.length} citations` : "grounded summary",
    },
  ];

  const needed = [1, 2, 3, 3, 4, 5];
  let running = false;
  return steps.map((s, i) => {
    let state: StepState = rank >= needed[i] ? "done" : "pending";
    if (s.key === "control" && res && res.step_count > 0) state = "done";
    if (s.key === "optimise" && plan) state = "done";
    if (s.key === "verify" && verif) state = verif.passed ? (verif.overall_verdict === "WARN" ? "warn" : "done") : "failed";
    if (s.key === "brief" && briefing) state = "done";
    if (state === "pending" && res?.status === "FAILED" && !running) {
      state = "failed";
      running = true;
    } else if (state === "pending" && busy && !running) {
      state = "running";
      running = true;
    }
    return { ...s, state };
  });
}

const DOT: Record<StepState, string> = {
  done: "bg-lime text-ink-primary ring-lime-strong",
  warn: "bg-ochre text-white ring-ochre",
  failed: "bg-brick text-white ring-brick",
  running: "bg-paper-card text-ink-muted ring-ink-muted border-2 border-dashed border-ink-muted animate-[spin_3s_linear_infinite]",
  pending: "bg-paper-card text-ink-muted ring-paper-line",
};

interface PipelineStepperProps {
  planResponse: PlanResponse | null;
  busy: boolean;
}

export function PipelineStepper({ planResponse, busy }: PipelineStepperProps) {
  const steps = buildSteps(planResponse, busy);
  return (
    <div className="card px-5 py-4">
      <div className="mb-3 flex items-center justify-between">
        <span className="eyebrow">Pipeline · stage A to E</span>
        <span className="font-mono text-[11px] text-ink-muted">
          {planResponse ? `${planResponse.session_id.slice(0, 14)}… · ${planResponse.status.toLowerCase()}` : "idle"}
        </span>
      </div>
      <ol className="grid grid-cols-3 gap-y-4 sm:grid-cols-6">
        {steps.map((step, i) => {
          const nextDone = i < steps.length - 1 && steps[i + 1].state !== "pending" && steps[i + 1].state !== "running";
          return (
            <li key={step.key} className="relative flex flex-col items-center text-center">
              {i < steps.length - 1 && (
                <span
                  aria-hidden="true"
                  className={`absolute left-1/2 top-[11px] hidden h-[2px] w-full sm:block ${
                    step.state === "done" && nextDone ? "bg-lime-strong" : "bg-paper-line"
                  }`}
                />
              )}
              <span
                className={`relative z-10 flex h-6 w-6 items-center justify-center rounded-full ring-2 ${DOT[step.state]}`}
              >
                {(step.state === "done" || step.state === "warn") && <Check className="h-3.5 w-3.5" strokeWidth={3} />}
                {step.state === "failed" && <X className="h-3.5 w-3.5" strokeWidth={3} />}
              </span>
              <span className="mt-2 text-[13px] font-semibold text-ink-primary">{step.label}</span>
              <span className="mt-0.5 max-w-[150px] truncate font-mono text-[10.5px] text-ink-muted">{step.caption}</span>
            </li>
          );
        })}
      </ol>
    </div>
  );
}

export default PipelineStepper;
