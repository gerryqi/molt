import { render } from "@testing-library/react";
import type { ReactElement } from "react";
import { I18nProvider } from "@/i18n";
import { AuthProvider } from "@/lib/AuthContext";
import { SummaryProvider } from "@/lib/SummaryContext";

export function renderApp(ui: ReactElement) {
  return render(
    <I18nProvider>
      <AuthProvider>
        <SummaryProvider>{ui}</SummaryProvider>
      </AuthProvider>
    </I18nProvider>,
  );
}
