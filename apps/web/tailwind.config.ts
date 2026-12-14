import type { Config } from "tailwindcss";

const config: Config = {
  darkMode: "class",
  content: [
    "./src/**/*.{js,ts,jsx,tsx,mdx}",
  ],
  theme: {
    extend: {
      colors: {
        surface: {
          light: "#FFFFFF",
          dark: "#000000",
        },
        raised: {
          light: "#F2F3F5",
          dark: "#17191C",
        },
        text: {
          light: "#000000",
          dark: "#FFFFFF",
        },
        muted: {
          light: "#5C6168",
          dark: "#A2A8B0",
        },
        accent: {
          light: "#1D4ED8",
          dark: "#3B6FF0",
        },
        danger: {
          light: "#C62828",
          dark: "#E5484D",
        },
      },
      fontFamily: {
        sans: ["Figtree", "system-ui", "sans-serif"],
      },
      fontSize: {
        xs: ["13px", { lineHeight: "1.5", fontWeight: "400" }],
        sm: ["15px", { lineHeight: "1.5", fontWeight: "400" }],
        base: ["17px", { lineHeight: "1.5", fontWeight: "400" }],
        lg: ["22px", { lineHeight: "1.3", fontWeight: "600" }],
        xl: ["28px", { lineHeight: "1.2", fontWeight: "700" }],
      },
      spacing: {
        "4": "4px",
        "8": "8px",
        "12": "12px",
        "16": "16px",
        "20": "20px",
        "24": "24px",
        "32": "32px",
        "40": "40px",
        "48": "48px",
        "56": "56px",
        "64": "64px",
      },
      borderRadius: {
        sheet: "16px",
        btn: "10px",
        input: "10px",
        full: "9999px",
      },
      boxShadow: {
        sheet: "0 4px 20px rgba(0,0,0,0.1)",
      },
      minHeight: {
        "touch": "48px",
      },
      minWidth: {
        "touch": "48px",
      },
    },
  },
  plugins: [],
};

export default config;