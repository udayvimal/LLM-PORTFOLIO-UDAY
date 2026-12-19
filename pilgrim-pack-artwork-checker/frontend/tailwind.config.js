/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      fontFamily: {
        sans: ["Inter", "ui-sans-serif", "system-ui", "-apple-system", "Segoe UI", "sans-serif"],
        mono: ["JetBrains Mono", "ui-monospace", "SFMono-Regular", "monospace"],
      },
      colors: {
        accent: { 50: "#eef6f2", 100: "#d5eadf", 500: "#2f7d5b", 600: "#256a4c", 700: "#1d553d" },
      },
    },
  },
  plugins: [],
};
