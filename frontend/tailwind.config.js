/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  darkMode: ["class", '[data-theme="dark"]'],
  theme: {
    extend: {
      colors: {
        bg: "var(--bg)", surface: "var(--surface)", surface2: "var(--surface2)", line: "var(--line)",
        ink: "var(--ink)", mute: "var(--mute)", violet: "var(--violet)", sky: "var(--sky)",
        ok: "var(--ok)", warn: "var(--warn)", bad: "var(--bad)",
      },
      fontFamily: { sans: ["'Public Sans'", "system-ui", "sans-serif"], display: ["Sora", "'Public Sans'", "system-ui", "sans-serif"] },
      boxShadow: { card: "0 1px 2px rgba(8,12,32,.18), 0 8px 24px -12px rgba(8,12,32,.35)" },
    },
  },
  plugins: [],
};
