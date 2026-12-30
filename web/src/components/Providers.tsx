"use client";

import type { ReactNode } from "react";
import { AuthProvider } from "@/lib/AuthContext";
import { I18nProvider } from "@/i18n";
import { SummaryProvider } from "@/lib/SummaryContext";

export function Providers({ children }: { children: ReactNode }) {
  return (
    <I18nProvider>
      <AuthProvider>
        <SummaryProvider>{children}</SummaryProvider>
      </AuthProvider>
    </I18nProvider>
  );
}
