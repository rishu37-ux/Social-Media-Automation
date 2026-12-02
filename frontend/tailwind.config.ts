import type { Config } from "tailwindcss";

export default {
  content: ["./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        // Signature palette: deep navy ink with an indigo accent. Chart series keep the validated
        // dataviz palette (see analytics); these are for chrome only.
        ink: { DEFAULT: "#0c1222", 2: "#151d33", 3: "#222c47" },
        brand: { 50: "#eef0ff", 100: "#e0e4ff", 500: "#5b5bf0", 600: "#4a46dc", 700: "#3c37b8" },
      },
      fontFamily: {
        sans: ["Inter", "Noto Sans Devanagari", "ui-sans-serif", "system-ui", "-apple-system", "Segoe UI", "sans-serif"],
      },
      boxShadow: {
        card: "0 1px 2px rgba(12,18,34,0.04), 0 1px 1px rgba(12,18,34,0.02)",
        lift: "0 8px 24px -12px rgba(12,18,34,0.18)",
      },
    },
  },
  plugins: [],
} satisfies Config;
