import type { Config } from "tailwindcss";

const config: Config = {
  darkMode: ["class"],
  content: ["./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        bg: "hsl(var(--bg))",
        "bg-deep": "hsl(var(--bg-deep))",
        fg: "hsl(var(--fg))",
        panel: "hsl(var(--panel))",
        panelFg: "hsl(var(--panel-fg))",
        border: "hsl(var(--border))",
        accent: {
          DEFAULT: "hsl(var(--accent))",
          fg: "hsl(var(--accent-fg))",
          muted: "hsl(var(--accent-muted))",
        },
        blue: {
          DEFAULT: "hsl(var(--blue))",
          muted: "hsl(var(--blue-muted))",
        },
        cyan: "hsl(var(--cyan))",
        purple: "hsl(var(--purple))",
        muted: {
          DEFAULT: "hsl(var(--muted))",
          fg: "hsl(var(--muted-fg))",
        },
        success: "#4ade80",
        warning: "#f59e0b",
        danger: "#f87171",
      },
      fontFamily: {
        sans: ["var(--font-sans)", "sans-serif"],
        mono: ["var(--font-mono)", "monospace"],
      },
      boxShadow: {
        /* Subtle panel lift */
        glow: "inset 0 1px 0 rgba(255,255,255,0.06), 0 4px 24px rgba(0,0,0,0.4), 0 1px 2px rgba(0,0,0,0.5)",
        /* Accent button glow */
        "glow-accent": "0 0 0 1px rgba(252,185,60,0.2), 0 8px 32px rgba(252,185,60,0.22), 0 2px 8px rgba(0,0,0,0.4)",
        /* Blue data glow */
        "glow-blue": "0 0 0 1px rgba(96,165,250,0.2), 0 8px 32px rgba(96,165,250,0.18), 0 2px 8px rgba(0,0,0,0.4)",
        /* Green success glow */
        "glow-green": "0 0 0 1px rgba(74,222,128,0.2), 0 8px 24px rgba(74,222,128,0.14)",
        /* Card outer */
        card: "inset 0 1px 0 rgba(255,255,255,0.07), 0 8px 40px rgba(0,0,0,0.5), 0 1px 3px rgba(0,0,0,0.6)",
        /* Inner panel (nested) */
        inner: "inset 0 2px 8px rgba(0,0,0,0.3), inset 0 1px 0 rgba(255,255,255,0.03)",
      },
      backgroundImage: {
        "gradient-radial": "radial-gradient(var(--tw-gradient-stops))",
        "gradient-conic": "conic-gradient(from 180deg at 50% 50%, var(--tw-gradient-stops))",
        "panel-gradient": "linear-gradient(180deg, rgba(22,30,50,0.98) 0%, rgba(12,17,34,0.98) 100%)",
        "accent-gradient": "linear-gradient(135deg, #fcba49 0%, #f59e0b 50%, #fcd34d 100%)",
        "blue-gradient": "linear-gradient(135deg, #93c5fd 0%, #60a5fa 100%)",
        "hero-gradient": "linear-gradient(135deg, rgba(252,185,60,0.12) 0%, rgba(96,165,250,0.08) 50%, rgba(139,92,246,0.06) 100%)",
      },
      animation: {
        "spin-slow": "spin-slow 8s linear infinite",
        "pulse-glow": "pulse-glow 2s ease-in-out infinite",
        float: "float 4s ease-in-out infinite",
        "gradient-shift": "gradient-shift 6s ease infinite",
        "slide-up": "slide-up 0.4s ease forwards",
        "scale-in": "scale-in 0.3s ease forwards",
        "count-up": "count-up 0.5s ease forwards",
        shimmer: "shimmer 2.5s linear infinite",
      },
      keyframes: {
        "spin-slow": {
          from: { transform: "rotate(0deg)" },
          to: { transform: "rotate(360deg)" },
        },
        "pulse-glow": {
          "0%, 100%": { opacity: "1" },
          "50%": { opacity: "0.5" },
        },
        float: {
          "0%, 100%": { transform: "translateY(0px)" },
          "50%": { transform: "translateY(-6px)" },
        },
        "gradient-shift": {
          "0%": { backgroundPosition: "0% 50%" },
          "50%": { backgroundPosition: "100% 50%" },
          "100%": { backgroundPosition: "0% 50%" },
        },
        "slide-up": {
          from: { opacity: "0", transform: "translateY(16px)" },
          to: { opacity: "1", transform: "translateY(0)" },
        },
        "scale-in": {
          from: { opacity: "0", transform: "scale(0.95)" },
          to: { opacity: "1", transform: "scale(1)" },
        },
        "count-up": {
          from: { opacity: "0", transform: "translateY(8px)" },
          to: { opacity: "1", transform: "translateY(0)" },
        },
        shimmer: {
          "0%": { backgroundPosition: "-200% center" },
          "100%": { backgroundPosition: "200% center" },
        },
      },
      borderRadius: {
        "4xl": "2rem",
        "5xl": "2.5rem",
      },
    },
  },
  plugins: [],
};

export default config;
