/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      fontFamily: {
        sans: ["'Inter Variable'", "Inter", "system-ui", "sans-serif"],
        mono: ["'JetBrains Mono'", "ui-monospace", "monospace"],
      },
      colors: {
        ink: { 950: "#07090c", 900: "#0b0f14", 850: "#0f141b", 800: "#131a22", 750: "#18212b", 700: "#1e2934", 600: "#2a3744", 500: "#3a4a59" },
        fg: { DEFAULT: "#e6edf3", muted: "#94a3b3", faint: "#5d6c7a" },
        brand: { DEFAULT: "#2dd4bf", dim: "#14b8a6", glow: "rgba(45,212,191,0.15)" },
        ok: "#22c55e", warn: "#f59e0b", high: "#f97316", crit: "#ef4444", info: "#38bdf8", violet: "#a78bfa",
      },
      boxShadow: { panel: "0 1px 0 0 rgba(255,255,255,0.03) inset, 0 8px 24px -12px rgba(0,0,0,0.6)" },
      keyframes: {
        fadein: { "0%": { opacity: 0, transform: "translateY(4px)" }, "100%": { opacity: 1, transform: "none" } },
        pulsering: { "0%": { boxShadow: "0 0 0 0 rgba(45,212,191,0.45)" }, "100%": { boxShadow: "0 0 0 8px rgba(45,212,191,0)" } },
        slidein: { "0%": { opacity: 0, transform: "translateX(16px)" }, "100%": { opacity: 1, transform: "none" } },
      },
      animation: { fadein: "fadein .35s ease-out both", pulsering: "pulsering 1.6s ease-out infinite", slidein: "slidein .3s ease-out both" },
    },
  },
  plugins: [],
};
