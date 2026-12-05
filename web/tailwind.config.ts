import type { Config } from "tailwindcss";

const v = (name: string) => `rgb(var(--${name}) / <alpha-value>)`;

const config: Config = {
  darkMode: ["selector", '[data-theme="dark"]'],
  content: ["./app/**/*.{ts,tsx}", "./components/**/*.{ts,tsx}", "./lib/**/*.{ts,tsx}"],
  theme: {
    extend: {
      // Theme colors are CSS variables (RGB channels) set in app/globals.css for light and dark.
      colors: {
        apricot: v("apricot"),
        "apricot-deep": v("apricot-deep"),
        "apricot-soft": v("apricot-soft"),
        slate: v("ink"),
        muted: v("muted"),
        line: v("line"),
        surface: v("surface"),
        raised: v("raised"),
        income: v("income"),
        expense: v("expense"),
        transfer: v("transfer"),
        agent: v("agent"),
        "agent-deep": v("agent-deep"),
        "agent-soft": v("agent-soft"),
        gold: v("gold"),
        "gold-ink": v("gold-ink"),
        violet: v("violet"),
        // The sidebar and hero panels stay dark in both themes.
        navy: "#0E1A2B",
        "navy-2": "#16263B",
      },
      fontFamily: {
        display: ["Manrope", "Noto Sans Armenian", "sans-serif"],
        body: ["Plus Jakarta Sans", "Noto Sans Armenian", "sans-serif"],
      },
      boxShadow: {
        card: "0 1px 2px rgba(20, 35, 58, 0.04), 0 1px 1px rgba(20, 35, 58, 0.02)",
        lift: "0 12px 32px -12px rgba(20, 35, 58, 0.18)",
        glow: "0 8px 24px -8px rgba(227, 106, 46, 0.55)",
      },
      maxWidth: {
        content: "1320px",
      },
      // Motion (app/globals.css turns all of it off for "reduce motion").
      keyframes: {
        "fade-up": { from: { opacity: "0", transform: "translateY(10px)" }, to: { opacity: "1", transform: "none" } },
        "fade-in": { from: { opacity: "0" }, to: { opacity: "1" } },
        pop: { from: { opacity: "0", transform: "translateY(-4px) scale(0.985)" }, to: { opacity: "1", transform: "none" } },
        "grow-y": { from: { transform: "scaleY(0)" }, to: { transform: "scaleY(1)" } },
        "grow-x": { from: { transform: "scaleX(0)" }, to: { transform: "scaleX(1)" } },
        sweep: { from: { "--sweep": "0%" }, to: { "--sweep": "100%" } },
        "ring-fill": { from: { strokeDasharray: "0 100" } },
        shimmer: { from: { backgroundPosition: "200% 0" }, to: { backgroundPosition: "-200% 0" } },
        "toast-in": { from: { opacity: "0", transform: "translateY(12px) scale(0.98)" }, to: { opacity: "1", transform: "none" } },
      },
      animation: {
        "fade-up": "fade-up 420ms cubic-bezier(0.2, 0.7, 0.2, 1) backwards",
        "fade-in": "fade-in 300ms ease-out backwards",
        pop: "pop 220ms cubic-bezier(0.2, 0.7, 0.2, 1) backwards",
        "grow-y": "grow-y 650ms cubic-bezier(0.2, 0.7, 0.2, 1) backwards",
        "grow-x": "grow-x 700ms cubic-bezier(0.2, 0.7, 0.2, 1) backwards",
        sweep: "sweep 900ms cubic-bezier(0.3, 0.7, 0.2, 1) backwards",
        "ring-fill": "ring-fill 900ms cubic-bezier(0.3, 0.7, 0.2, 1) backwards",
        shimmer: "shimmer 1.6s linear infinite",
        "toast-in": "toast-in 260ms cubic-bezier(0.2, 0.7, 0.2, 1) backwards",
      },
    },
  },
  plugins: [],
};
export default config;
