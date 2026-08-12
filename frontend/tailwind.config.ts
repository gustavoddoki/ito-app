import type { Config } from "tailwindcss";

const config: Config = {
  darkMode: ["class"],
  content: ["./app/**/*.{ts,tsx}", "./components/**/*.{ts,tsx}", "./lib/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        background: "var(--bg)",
        foreground: "var(--ink)",
        border: "var(--line)",
        muted: "var(--muted)",
        primary: "var(--green)",
        accent: "var(--blue)",
        destructive: "var(--coral)",
      },
      borderRadius: {
        lg: "8px",
        md: "8px",
        sm: "6px",
      },
    },
  },
  plugins: [],
};

export default config;
