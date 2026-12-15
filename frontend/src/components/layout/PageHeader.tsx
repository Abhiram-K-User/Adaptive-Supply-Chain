import type { ReactNode } from "react";

export interface PageMeta {
  index: string;
  section: string;
  /** Title is written as [lead, italic accent, tail]. */
  title: [string, string, string?];
  description: string;
}

export const PAGE_META: Record<string, PageMeta> = {
  routes: {
    index: "00",
    section: "Routes",
    title: ["From here ", "to there", "."],
    description:
      "Pick a source and a destination. You get every route between them, and what is disrupting each one right now.",
  },
  overview: {
    index: "01",
    section: "Operations",
    title: ["The corridor, ", "at a glance", "."],
    description:
      "Port-to-plant flows across India's automotive logistics network, the disruptions acting on them, and the plan that is currently in force.",
  },
  network: {
    index: "02",
    section: "Operations",
    title: ["Every port, plant ", "and link", "."],
    description:
      "The calibrated multigraph: gateways, inland container depots and assembly plants, with live capacity on each road and rail edge.",
  },
  forecasting: {
    index: "03",
    section: "Intelligence",
    title: ["Demand ahead, ", "line-stops avoided", "."],
    description:
      "Measured port activity, 7-day conformal forecasts, live weather at every node, and time-to-line-stop from the current plan.",
  },
  risk: {
    index: "04",
    section: "Intelligence",
    title: ["What is disrupted, ", "and how badly", "."],
    description:
      "GDACS, GDELT, IMD and PortWatch signals resolved to canonical corridor entities, with corroboration and severity for each event.",
  },
  optimization: {
    index: "05",
    section: "Decision",
    title: ["One plan, ", "solved twice", "."],
    description:
      "OR-Tools and HiGHS solve the same flow problem. A plan passes only when their objectives agree within 1% and the L1 to L3 verifier signs off.",
  },
  analytics: {
    index: "06",
    section: "Decision",
    title: ["Every decision, ", "on the record", "."],
    description:
      "Operator traces, cited evidence, approvals and the benchmark results behind each recommendation.",
  },
};

interface PageHeaderProps {
  tab: string;
  aside?: ReactNode;
}

export function PageHeader({ tab, aside }: PageHeaderProps) {
  const meta = PAGE_META[tab] ?? PAGE_META.overview;
  const [lead, accent, tail] = meta.title;
  return (
    <header className="flex flex-wrap items-end justify-between gap-6 pb-6 pt-2">
      <div className="max-w-3xl">
        <div className="eyebrow mb-3">
          § {meta.index} <span className="mx-1.5 text-ink-muted/60">/</span> {meta.section}
        </div>
        <h1 className="display text-[44px] sm:text-[56px]">
          {lead}
          <em className="italic text-olive-600">{accent}</em>
          {tail}
        </h1>
        <p className="mt-3 max-w-2xl text-[15px] leading-relaxed text-ink-secondary">
          {meta.description}
        </p>
      </div>
      {aside && <div className="shrink-0">{aside}</div>}
    </header>
  );
}

export default PageHeader;
