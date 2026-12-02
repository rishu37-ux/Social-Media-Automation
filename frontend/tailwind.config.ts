import type { Config } from "tailwindcss";

export default {
  content: ["./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        // Signature palette: midnight navy with a champagne-gold accent. Chart series keep the
        // validated dataviz palette (see analytics); these are for the interface only.
        ink: { DEFAULT: "#0e1a2b", 2: "#15253b", 3: "#20334f" },
        brand: { 50: "#eef2f8", 100: "#dbe3ef", 500: "#2d4a7c", 600: "#233c66", 700: "#1a2e50" },
        gold: { 50: "#f8f3ea", 100: "#efe3cc", 400: "#cfae74", 500: "#b8935a", 600: "#9a7843", 700: "#7a5e33" },
        paper: "#f6f5f1",
      },
      fontFamily: {
        sans: ["Inter", "Noto Sans Devanagari", "ui-sans-serif", "system-ui", "-apple-system", "Segoe UI", "sans-serif"],
        display: ["Playfair Display", "Georgia", "Cambria", "Times New Roman", "serif"],
      },
      boxShadow: {
        card: "0 1px 2px rgba(14,26,43,0.04), 0 2px 6px -2px rgba(14,26,43,0.04)",
        lift: "0 8px 24px -12px rgba(12,18,34,0.18)",
      },
    },
  },
  plugins: [],
} satisfies Config;
