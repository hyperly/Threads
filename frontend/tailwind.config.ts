import type { Config } from "tailwindcss";
import animate from "tailwindcss-animate";

const token = (name: string) => `hsl(var(--${name}) / <alpha-value>)`;

const config: Config = {
  darkMode: "class",
  content: ["./src/**/*.{js,ts,jsx,tsx,mdx}"],
  theme: {
    extend: {
      colors: {
        background: token("background"),
        foreground: token("foreground"),
        card: { DEFAULT: token("card"), foreground: token("card-foreground") },
        muted: { DEFAULT: token("muted"), foreground: token("muted-foreground") },
        border: token("border"),
        primary: { DEFAULT: token("primary"), foreground: token("primary-foreground") },
        success: token("success"),
        warning: token("warning"),
        danger: token("danger"),
        info: token("info"),
        "accent-pr": token("accent-pr"),
      },
      // 圆角只保留 3 级：sm(6) / md(10) / lg(14)，旧类名就近映射
      borderRadius: {
        DEFAULT: "var(--radius-sm)",
        sm: "var(--radius-sm)",
        md: "var(--radius-md)",
        lg: "var(--radius-md)",
        xl: "var(--radius-lg)",
        "2xl": "var(--radius-lg)",
      },
      // 阴影只保留 2 级
      boxShadow: {
        sm: "0 1px 2px 0 rgb(15 23 42 / 0.06)",
        DEFAULT: "0 1px 2px 0 rgb(15 23 42 / 0.06)",
        md: "0 8px 24px -6px rgb(15 23 42 / 0.16)",
        lg: "0 8px 24px -6px rgb(15 23 42 / 0.16)",
        xl: "0 8px 24px -6px rgb(15 23 42 / 0.16)",
        "2xl": "0 8px 24px -6px rgb(15 23 42 / 0.16)",
      },
      fontFamily: {
        sans: ["Inter", "PingFang SC", "HarmonyOS Sans SC", "Microsoft YaHei", "system-ui", "sans-serif"],
      },
      fontSize: {
        xs: ["12px", "16px"],
        sm: ["14px", "20px"],
        base: ["14px", "22px"],
        md: ["16px", "24px"],
        lg: ["20px", "28px"],
      },
    },
  },
  plugins: [animate],
};

export default config;
