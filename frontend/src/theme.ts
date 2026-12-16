/**
 * Design tokens shared by SVG charts, Leaflet and Cytoscape, which cannot read Tailwind classes.
 * Keep in sync with tailwind.config.js. Visual language follows mitigata.com: white surfaces,
 * hairline borders, near-black ink, brand green for primary actions, coral reserved for problems.
 */

export const ink = {
  primary: "#0B0F19",
  secondary: "#4B5563",
  muted: "#8A919C",
} as const;

export const surface = {
  page: "#F7F8FA",
  card: "#FFFFFF",
  sunk: "#F3F4F6",
  line: "#E5E7EB",
  lineStrong: "#D1D5DB",
  hover: "#F3F4F6",
} as const;

export const brand = {
  green: "#4CD07D", // primary action fill (dark text on it)
  greenStrong: "#34BE69",
  greenInk: "#15803D", // green used as text / thin marks on white
  greenSoft: "#E8F8EE",
  coral: "#D9503F", // disruption, alerts, headline accent
  coralSoft: "#FCEBE8",
} as const;

/**
 * Categorical series slots, validated with the dataviz palette checker on #FFFFFF
 * (lightness band, chroma floor, adjacent + all-pairs CVD separation all pass).
 * Slot 2 (amber) is below 3:1 contrast, so series always ship with a legend or direct label.
 * Never cycle: a 4th+ category folds into `other`.
 */
export const series = ["#2563EB", "#C98A04", "#0D9488"] as const;
export const seriesOther = "#94A3B8";

/** De-emphasis for baselines / reference series. */
export const reference = "#9CA3AF";

/** Status colours carry meaning only alongside an icon or label. */
export const status = {
  good: "#16A34A",
  warning: "#D97706",
  serious: "#EA580C",
  critical: "#DC2626",
} as const;

/** Transport modes keep fixed identities everywhere (map, charts, tables). */
export const mode = {
  ROAD: series[0],
  INTERMODAL_RAIL: series[2],
  RAIL: series[2],
} as const;

export const chart = {
  grid: surface.line,
  axisText: ink.muted,
  font: '"Inter Variable", Inter, system-ui, sans-serif',
  mono: '"JetBrains Mono Variable", "JetBrains Mono", ui-monospace, monospace',
} as const;

/** Shared motion presets (framer-motion). Short, ease-out, no bounce. */
export const motionPreset = {
  page: {
    initial: { opacity: 0, y: 8 },
    animate: { opacity: 1, y: 0 },
    exit: { opacity: 0, y: -4 },
    transition: { duration: 0.22, ease: [0.22, 1, 0.36, 1] },
  },
  fadeUp: {
    initial: { opacity: 0, y: 6 },
    animate: { opacity: 1, y: 0 },
    transition: { duration: 0.28, ease: [0.22, 1, 0.36, 1] },
  },
} as const;
