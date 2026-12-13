/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        ink: "#0e100f", panel: "#151816", raised: "#1b1f1d", line: "#252a27", "line-strong": "#323936",
        text: "#d9ddda", muted: "#8c948f", faint: "#5f6762",
        emerald: { DEFAULT: "#3d9a77", soft: "#58b08f", dim: "#1c3a2f" },
        amber: { DEFAULT: "#b08a3e", dim: "#3a2f18" }, danger: { DEFAULT: "#c0645b", dim: "#3b211f" },
      },
      fontFamily: {
        sans: ['"IBM Plex Sans"', "ui-sans-serif", "system-ui", "-apple-system", "Segoe UI", "sans-serif"],
        mono: ['"IBM Plex Mono"', "ui-monospace", "SFMono-Regular", "Menlo", "monospace"],
      },
    },
  },
  plugins: [],
};
