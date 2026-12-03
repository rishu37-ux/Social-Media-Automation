import type { Config } from "tailwindcss";

export default {
  content: ["./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        // Signature palette: deep oxblood with a champagne-gold accent and crimson for actions.
        // Chart series keep the validated dataviz palette (see analytics); these are for the interface only.
        ink: { DEFAULT: "#2a0a10", 2: "#3b0d16", 3: "#55141f" },
        brand: { 50: "#fcf0f1", 100: "#f6d9dc", 500: "#a3192b", 600: "#861424", 700: "#6b0f1c" },
        gold: { 50: "#faf4e8", 100: "#f1e3c6", 400: "#d4b06a", 500: "#bf9550", 600: "#9c763a", 700: "#7a5b2b" },
        paper: "#f8f4ee",
      },
      fontFamily: {
        sans: ["Inter", "Noto Sans Devanagari", "ui-sans-serif", "system-ui", "-apple-system", "Segoe UI", "sans-serif"],
        display: ["Playfair Display", "Georgia", "Cambria", "Times New Roman", "serif"],
      },
      boxShadow: {
        card: "0 1px 2px rgba(42,10,16,0.04), 0 2px 6px -2px rgba(42,10,16,0.04)",
        lift: "0 8px 24px -12px rgba(12,18,34,0.18)",
      },
    },
  },
  plugins: [],
} satisfies Config;
