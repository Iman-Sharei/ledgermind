import type { Config } from "tailwindcss";

const config: Config = {
  content: ["./app/**/*.{ts,tsx}", "./components/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        apricot: "#E36A2E",
        "apricot-deep": "#B84E1A",
        slate: "#14233A",
        muted: "#5C6B7A",
        surface: "#F4F6F8",
        income: "#1F8A5B",
        expense: "#C45C3E",
        transfer: "#3D6B8F",
        agent: "#2A5F8F",
      },
      fontFamily: {
        display: ["Manrope", "Noto Sans Armenian", "sans-serif"],
        body: ["Plus Jakarta Sans", "Noto Sans Armenian", "sans-serif"],
      },
    },
  },
  plugins: [],
};
export default config;
