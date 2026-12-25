import type { Config } from "tailwindcss";

const config: Config = {
  darkMode: "class",
  content: ["./src/**/*.{js,ts,jsx,tsx,mdx}"],
  theme: {
    extend: {
      colors: {
        teal: {
          DEFAULT: "#006B74",
          dark: "#00545B",
          deep: "#003F45",
          soft: "#EAF4F4",
          mint: "#D7ECEC",
          input: "#EEF3F3",
        },
        cream: { DEFAULT: "#FFF3D6", deep: "#F5D98B", text: "#7A5A12" },
        ink: "#12292C",
        // Legacy token names kept so older routes inherit the dispatch palette.
        surface: { light: "#FFFFFF", dark: "#0B1D1F" },
        raised: { light: "#EEF3F3", dark: "#163033" },
        text: { light: "#12292C", dark: "#FFFFFF" },
        muted: { light: "#51666A", dark: "#A9BDBF" },
        accent: { light: "#006B74", dark: "#2FA3AD" },
        danger: { light: "#C62828", dark: "#E5484D" },
      },
      fontFamily: { sans: ["var(--font-figtree)", "Figtree", "system-ui", "sans-serif"] },
      fontSize: {
        xs: ["13px", { lineHeight: "1.45" }],
        sm: ["15px", { lineHeight: "1.5" }],
        base: ["17px", { lineHeight: "1.5" }],
        lg: ["22px", { lineHeight: "1.3", fontWeight: "600" }],
        xl: ["28px", { lineHeight: "1.2", fontWeight: "700" }],
      },
      borderRadius: { sheet: "28px", btn: "14px", input: "14px" },
      boxShadow: {
        sheet: "0 -8px 32px rgba(0,63,69,0.14)",
        card: "0 2px 14px rgba(0,63,69,0.08)",
        phone: "0 24px 70px rgba(0,63,69,0.28)",
      },
      minHeight: { touch: "48px" },
      minWidth: { touch: "48px" },
      keyframes: {
        "fade-up": { from: { opacity: "0", transform: "translateY(14px)" }, to: { opacity: "1", transform: "translateY(0)" } },
        "sheet-up": { from: { opacity: "0.4", transform: "translateY(36px)" }, to: { opacity: "1", transform: "translateY(0)" } },
        "pop-in": { "0%": { opacity: "0", transform: "scale(0.92)" }, "70%": { transform: "scale(1.03)" }, "100%": { opacity: "1", transform: "scale(1)" } },
        radar: { "0%": { transform: "scale(0.35)", opacity: "0.55" }, "100%": { transform: "scale(1)", opacity: "0" } },
        "route-dash": { to: { strokeDashoffset: "-28" } },
        "check-draw": { from: { strokeDashoffset: "60" }, to: { strokeDashoffset: "0" } },
        "toast-in": { from: { opacity: "0", transform: "translateY(12px) scale(0.97)" }, to: { opacity: "1", transform: "translateY(0) scale(1)" } },
      },
      animation: {
        "fade-up": "fade-up 0.45s cubic-bezier(0.22,1,0.36,1) both",
        "sheet-up": "sheet-up 0.5s cubic-bezier(0.22,1,0.36,1) both",
        "pop-in": "pop-in 0.45s cubic-bezier(0.22,1,0.36,1) both",
        radar: "radar 1.8s ease-out infinite",
        "route-dash": "route-dash 1.2s linear infinite",
        "check-draw": "check-draw 0.6s 0.15s ease-out both",
        "toast-in": "toast-in 0.35s cubic-bezier(0.22,1,0.36,1) both",
      },
    },
  },
  plugins: [],
};

export default config;
