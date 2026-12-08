"use client";

import * as React from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { Toaster } from "sonner";
import { TooltipProvider } from "@/components/ui/tooltip";
import { LocaleProvider } from "@/lib/i18n/locale";
import { ThemeProvider } from "@/lib/theme/theme";
import { WorkspaceProvider } from "@/lib/workspace/workspace";

export function Providers({ children }: { children: React.ReactNode }) {
  const [queryClient] = React.useState(
    () =>
      new QueryClient({
        defaultOptions: {
          queries: {
            staleTime: 20_000,
            refetchOnWindowFocus: false,
            retry: 1,
          },
        },
      }),
  );

  return (
    <ThemeProvider>
      <LocaleProvider>
        <WorkspaceProvider>
          <QueryClientProvider client={queryClient}>
            <TooltipProvider delayDuration={200}>
              {children}
              <Toaster richColors position="top-right" closeButton duration={4000} />
            </TooltipProvider>
          </QueryClientProvider>
        </WorkspaceProvider>
      </LocaleProvider>
    </ThemeProvider>
  );
}
