"use client";

import { createContext, useContext, type ReactNode } from "react";
import { useSummary, type SummaryState } from "@/lib/useSummary";

const SummaryContext = createContext<SummaryState | null>(null);

export function SummaryProvider({ children }: { children: ReactNode }) {
  const state = useSummary();
  return <SummaryContext.Provider value={state}>{children}</SummaryContext.Provider>;
}

export function useSummaryContext(): SummaryState {
  const ctx = useContext(SummaryContext);
  if (!ctx) {
    throw new Error("useSummaryContext must be used inside SummaryProvider");
  }
  return ctx;
}
