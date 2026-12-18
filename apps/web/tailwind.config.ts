import type { Config } from "tailwindcss";

const config: Config = {
  content: ["./src/**/*.{js,ts,jsx,tsx,mdx}"],
  theme: {
    extend: {
      colors: {
        nexora: {
          bg: "#0a0b14",
          panel: "#141527",
          panelSoft: "#181a34",
          border: "#2a2c4a",
          text: "#e8e9f5",
          muted: "#8a8fb0",
          cyan: "#4fd1ff",
          violet: "#8b7cf6",
          pink: "#ff5fa2",
          amber: "#ffb347",
          emerald: "#3ddc97",
        },
      },
      fontFamily: {
        sans: ["var(--font-sans)", "system-ui", "sans-serif"],
        mono: ["var(--font-mono)", "ui-monospace", "SFMono-Regular", "monospace"],
      },
    },
  },
  plugins: [],
};

export default config;
