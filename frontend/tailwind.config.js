/** @type {import('tailwindcss').Config} */
import colors from "tailwindcss/colors";

// Single light "paper" theme. The token names (light.*, google.*) are kept because ~1,400
// class references use them; their values now carry the paper / ink / olive palette.
const ink = {
  primary: "#1B1B18",
  secondary: "#57544B",
  muted: "#8B877C",
};

export default {
  // Dark variants left in components never match: there is no dark theme.
  darkMode: ["class", "[data-never-dark]"],
  content: ["./index.html", "./src/**/*.{js,ts,jsx,tsx}"],
  theme: {
    extend: {
      colors: {
        paper: {
          DEFAULT: "#F3F0E8",
          card: "#FBFAF6",
          sunk: "#F6F3EC",
          line: "#E4DFD3",
          hover: "#EFEBE1",
        },
        ink,
        olive: {
          50: "#F4F6E6",
          100: "#E8EDC8",
          200: "#D3DC9C",
          500: "#6B7D22",
          600: "#56661A",
          700: "#44520F",
          800: "#343F0B",
        },
        lime: {
          ...colors.lime,
          soft: "#EEF6C6",
          DEFAULT: "#D4EE5E",
          strong: "#C4E043",
        },
        brick: { DEFAULT: "#B4432E", soft: "#F6E3DC" },
        ochre: { DEFAULT: "#B7811A", soft: "#F6EBCF" },
        moss: { DEFAULT: "#2F7A4D", soft: "#E0EEDF" },
        harbor: { DEFAULT: "#2F5F8A", soft: "#E1EAF1" },
        umber: { DEFAULT: "#8A5A2B", soft: "#F1E6DA" },

        light: {
          bg: "#F3F0E8",
          sidebar: "#FBFAF6",
          surface: "#FBFAF6",
          card: "#FBFAF6",
          cardElevated: "#F6F3EC",
          secondary: "#F6F3EC",
          elevated: "#F6F3EC",
          border: "#E4DFD3",
          hover: "#EFEBE1",
          text: ink,
        },
        // Legacy surface tokens that had no light variant.
        panel: "#FBFAF6",
        panel2: "#F6F3EC",
        line: "#E4DFD3",
        // Semantic roles kept under their old names.
        google: {
          blue: "#56661A",
          red: "#B4432E",
          yellow: "#B7811A",
          green: "#2F7A4D",
        },
        gdg: {
          blue: "#56661A",
          red: "#B4432E",
          yellow: "#B7811A",
          green: "#2F7A4D",
        },
        // No purple anywhere: violet-family utilities render as a muted blue-grey.
        purple: colors.slate,
        violet: colors.slate,
        fuchsia: colors.slate,
        indigo: colors.slate,
        industrial: colors.stone,
        slate: colors.stone,
        gray: colors.stone,
        blue: {
          50: "#F4F6E6",
          100: "#E8EDC8",
          200: "#D3DC9C",
          300: "#B9C774",
          400: "#8FA03A",
          500: "#6B7D22",
          600: "#56661A",
          700: "#44520F",
          800: "#343F0B",
          900: "#262E08",
          950: "#181D05",
        },
      },
      fontFamily: {
        sans: ['"DM Sans Variable"', '"DM Sans"', "system-ui", "sans-serif"],
        serif: ['"Instrument Serif"', "Georgia", "serif"],
        display: ['"Instrument Serif"', "Georgia", "serif"],
        mono: ['"JetBrains Mono Variable"', '"JetBrains Mono"', "ui-monospace", "monospace"],
      },
      borderRadius: {
        md: "10px",
        lg: "12px",
        xl: "16px",
        "2xl": "20px",
      },
      boxShadow: {
        xs: "0 1px 0 0 rgba(60, 50, 20, 0.04)",
        subtle: "0 1px 2px 0 rgba(60, 50, 20, 0.05)",
        sm: "0 1px 2px 0 rgba(60, 50, 20, 0.05), 0 0 0 1px rgba(60, 50, 20, 0.02)",
        card: "0 1px 2px 0 rgba(60, 50, 20, 0.05), 0 8px 24px -16px rgba(60, 50, 20, 0.18)",
        "dark-card": "none",
        elevated: "0 2px 4px 0 rgba(60, 50, 20, 0.06), 0 16px 40px -20px rgba(60, 50, 20, 0.28)",
        lg: "0 2px 4px 0 rgba(60, 50, 20, 0.06), 0 16px 40px -20px rgba(60, 50, 20, 0.28)",
      },
      letterSpacing: {
        label: "0.08em",
      },
    },
  },
  plugins: [],
};
