import type { Config } from "tailwindcss";

const config: Config = {
  darkMode: ["class"],
  content: ["./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        bg: "var(--bg)",
        "bg-deep": "var(--bg-deep)",
        "bg-nav": "var(--bg-nav)",
        fg: "var(--fg)",
        "fg-secondary": "var(--fg-secondary)",
        panel: "var(--panel)",
        "panel-secondary": "var(--panel-secondary)",
        panelFg: "var(--fg)",
        border: "var(--border)",
        "border-strong": "var(--border-strong)",
        accent: {
          DEFAULT: "var(--accent)",
          strong: "var(--accent-strong)",
          fg: "var(--accent-fg)",
          muted: "var(--accent-muted)",
        },
        blue: {
          DEFAULT: "var(--info)",
          muted: "var(--info-muted)",
        },
        cyan: "var(--info)",
        purple: "var(--fg-secondary)",
        muted: {
          DEFAULT: "var(--panel-secondary)",
          fg: "var(--fg-muted)",
        },
        success: "var(--success)",
        warning: "var(--warning)",
        danger: "var(--danger)",
      },
      fontFamily: {
        sans: ["var(--font-sans)", "system-ui", "sans-serif"],
        mono: ["var(--font-mono)", "ui-monospace", "monospace"],
      },
      boxShadow: {
        overlay: "0 12px 32px rgba(0, 0, 0, 0.48), 0 1px 3px rgba(0, 0, 0, 0.4)",
        card: "none",
        glow: "none",
        "glow-accent": "none",
        "glow-blue": "none",
        "glow-green": "none",
        inner: "none",
      },
      borderRadius: {
        sm: "4px",
        DEFAULT: "6px",
        md: "6px",
        lg: "8px",
        xl: "8px",
        "2xl": "8px",
      },
    },
  },
  plugins: [],
};

export default config;
