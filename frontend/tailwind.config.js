/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        canvas: "#F7F3EC",
        surface: "#FFFCF7",
        "surface-elevated": "#F2ECE1",
        "surface-muted": "#EAE2D4",
        border: "#E3DACB",
        "border-strong": "#CFC3B0",
        ink: "#221F1A",
        "ink-soft": "#5C5449",
        "ink-muted": "#8A8072",
        terracotta: {
          DEFAULT: "#C26A4A",
          soft: "#F7E6DF",
          deep: "#A45336",
        },
        sage: {
          DEFAULT: "#4D7C6B",
          soft: "#E4EFEA",
          deep: "#386052",
        },
        amberwarm: {
          DEFAULT: "#C98A2E",
          soft: "#FBF1DE",
        },
        indigoquiet: {
          DEFAULT: "#596094",
          soft: "#EAECF6",
        },
        clay: {
          DEFAULT: "#B85450",
          soft: "#F8E5E4",
        },
      },
      fontFamily: {
        sans: ["Plus Jakarta Sans", "system-ui", "sans-serif"],
        serif: ["Instrument Serif", "Georgia", "serif"],
        mono: ["JetBrains Mono", "ui-monospace", "monospace"],
      },
      boxShadow: {
        soft: "0 1px 2px rgba(34, 31, 26, 0.04), 0 8px 24px -12px rgba(34, 31, 26, 0.08)",
        float: "0 12px 40px -16px rgba(34, 31, 26, 0.14), 0 2px 6px rgba(34, 31, 26, 0.04)",
      },
    },
  },
  plugins: [],
};
