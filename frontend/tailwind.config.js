/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,ts,jsx,tsx}"],
  theme: {
    extend: {
      colors: {
        terminal: {
          bg: "#0b1120",
          surface: "#111827",
          panel: "#151f32",
          border: "#1f2937",
        },
      },
    },
  },
  plugins: [],
};
