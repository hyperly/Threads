import React, { useEffect } from "react";
import type { Preview } from "@storybook/nextjs";
import { TooltipProvider } from "../src/components/ui/tooltip";
import { LocaleProvider, useLocale, type AppLocale } from "../src/lib/i18n/locale";
import "../src/app/globals.css";

function StoryWrapper({
  locale,
  theme,
  children,
}: {
  locale: AppLocale;
  theme: "light" | "dark";
  children: React.ReactNode;
}) {
  const { setLocale } = useLocale();

  useEffect(() => {
    setLocale(locale);
  }, [locale, setLocale]);

  useEffect(() => {
    document.documentElement.classList.toggle("dark", theme === "dark");
    return () => {
      document.documentElement.classList.remove("dark");
    };
  }, [theme]);

  return (
    <div className="min-h-[120px] bg-background p-4 text-foreground">
      <TooltipProvider delayDuration={150}>{children}</TooltipProvider>
    </div>
  );
}

const preview: Preview = {
  tags: ["autodocs"],
  globalTypes: {
    theme: {
      description: "Global color theme",
      toolbar: {
        title: "Theme",
        icon: "mirror",
        items: [
          { value: "light", title: "Light" },
          { value: "dark", title: "Dark" },
        ],
        dynamicTitle: true,
      },
    },
    locale: {
      description: "UI Language",
      toolbar: {
        title: "Locale",
        icon: "globe",
        items: [
          { value: "zh-CN", title: "中文 (zh-CN)" },
          { value: "en-US", title: "English (en-US)" },
        ],
        dynamicTitle: true,
      },
    },
  },
  initialGlobals: {
    theme: "light",
    locale: "zh-CN",
  },
  decorators: [
    (Story, context) => {
      const theme = (context.globals.theme as "light" | "dark") || "light";
      const locale = (context.globals.locale as AppLocale) || "zh-CN";
      return (
        <LocaleProvider>
          <StoryWrapper theme={theme} locale={locale}>
            <Story />
          </StoryWrapper>
        </LocaleProvider>
      );
    },
  ],
  parameters: {
    controls: {
      matchers: {
        color: /(background|color)$/i,
        date: /Date$/i,
      },
    },
  },
};

export default preview;
