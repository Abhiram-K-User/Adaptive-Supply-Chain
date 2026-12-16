/** @type {import('tailwindcss').Config} */
import colors from "tailwindcss/colors";

// Single light theme modelled on mitigata.com: white cards on a near-white page, hairline borders,
// near-black ink, brand green for primary actions and coral for problems.
// Token names (paper.*, light.*, olive.*, lime.*, google.*) are kept because ~1,400 class references
// use them; only their values changed. Mirror any change in src/theme.ts (used by SVG / map code).
const ink = {
  primary: "#0B0F19",
  secondary: "#4B5563",
  muted: "#8A919C",
};

// Brand green ramp. "olive" and the legacy "blue" alias both resolve to it (primary accent).
const green = {
  50: "#F0FBF4",
  100: "#DDF6E6",
  200: "#B8ECCB",
  300: "#86DDA6",
  400: "#4CD07D",
  500: "#22A55A",
  600: "#15803D",
  700: "#126B34",
  800: "#0F562B",
  900: "#0B4122",
  950: "#062513",
};

// Coral ramp (brand "problem" colour, as on mitigata.com). rose/red resolve to it.
const coral = {
  50: "#FDF3F1",
  100: "#FBE4E0",
  200: "#F6C7BF",
  300: "#EFA193",
  400: "#E5735F",
  500: "#D9503F",
  600: "#C03B2B",
  700: "#9F2F22",
  800: "#80281E",
  900: "#69241C",
  950: "#3A100B",
};

export default {
  // Dark variants left in components never match: there is no dark theme.
  darkMode: ["class", "[data-never-dark]"],
  content: ["./index.html", "./src/**/*.{js,ts,jsx,tsx}"],
  theme: {
    extend: {
      colors: {
        paper: {
          DEFAULT: "#F7F8FA",
          card: "#FFFFFF",
          sunk: "#F3F4F6",
          line: "#E5E7EB",
          hover: "#F3F4F6",
          elevated: "#FFFFFF",
        },
        ink,
        olive: green,
        lime: {
          ...colors.lime,
          soft: "#E8F8EE",
          DEFAULT: "#4CD07D",
          strong: "#34BE69",
        },
        brand: {
          green: "#4CD07D",
          ink: "#15803D",
          coral: "#D9503F",
          "coral-soft": "#FCEBE8",
        },
        brick: { DEFAULT: "#D9503F", soft: "#FCEBE8" },
        ochre: { DEFAULT: "#B45309", soft: "#FEF3E2" },
        moss: { DEFAULT: "#15803D", soft: "#E8F8EE" },
        harbor: { DEFAULT: "#2563EB", soft: "#E8EFFE" },
        umber: { DEFAULT: "#475569", soft: "#EEF1F5" },

        light: {
          bg: "#F7F8FA",
          sidebar: "#FFFFFF",
          surface: "#FFFFFF",
          card: "#FFFFFF",
          cardElevated: "#F9FAFB",
          secondary: "#F3F4F6",
          elevated: "#F9FAFB",
          border: "#E5E7EB",
          hover: "#F3F4F6",
          text: ink,
        },
        panel: "#FFFFFF",
        panel2: "#F9FAFB",
        line: "#E5E7EB",
        // Semantic roles kept under their old names.
        google: {
          blue: "#15803D",
          red: "#D9503F",
          yellow: "#B45309",
          green: "#15803D",
        },
        gdg: {
          blue: "#15803D",
          red: "#D9503F",
          yellow: "#B45309",
          green: "#15803D",
        },
        purple: colors.slate,
        violet: colors.slate,
        fuchsia: colors.slate,
        indigo: colors.slate,
        industrial: colors.slate,
        stone: colors.gray,
        slate: colors.slate,
        gray: colors.gray,
        blue: green,
        // Ad-hoc palette families used across older components resolve onto the brand system:
        // greens/teals/cyans -> brand green, rose/red -> coral, sky -> a true info blue.
        emerald: green,
        teal: green,
        cyan: green,
        rose: coral,
        red: coral,
        coral,
        sky: colors.blue,
      },
      fontFamily: {
        sans: ['"Inter Variable"', "Inter", "system-ui", "sans-serif"],
        // Serif display faces are retired: headings use the same sans, heavier and tighter.
        serif: ['"Inter Variable"', "Inter", "system-ui", "sans-serif"],
        display: ['"Inter Variable"', "Inter", "system-ui", "sans-serif"],
        mono: ['"JetBrains Mono Variable"', '"JetBrains Mono"', "ui-monospace", "monospace"],
      },
      borderRadius: {
        md: "8px",
        lg: "10px",
        xl: "14px",
        "2xl": "18px",
      },
      boxShadow: {
        xs: "0 1px 0 0 rgba(15, 23, 42, 0.03)",
        subtle: "0 1px 2px 0 rgba(15, 23, 42, 0.04)",
        sm: "0 1px 2px 0 rgba(15, 23, 42, 0.04)",
        card: "0 1px 2px 0 rgba(15, 23, 42, 0.04)",
        "dark-card": "none",
        elevated: "0 1px 2px 0 rgba(15, 23, 42, 0.04), 0 12px 32px -12px rgba(15, 23, 42, 0.16)",
        lg: "0 1px 2px 0 rgba(15, 23, 42, 0.04), 0 12px 32px -12px rgba(15, 23, 42, 0.16)",
      },
      letterSpacing: {
        label: "0.12em",
      },
      keyframes: {
        "fade-in": { from: { opacity: "0" }, to: { opacity: "1" } },
      },
      animation: {
        "fade-in": "fade-in 200ms ease-out",
      },
    },
  },
  plugins: [],
};
