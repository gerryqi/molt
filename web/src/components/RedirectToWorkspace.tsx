"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";
import { useI18n } from "@/i18n";

const ROLE_SUB_TABS = ["overview", "trace", "work", "log"];

export function RedirectToWorkspace({ tab }: { tab: string }) {
  const router = useRouter();
  const { t } = useI18n();
  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const legacyTab = params.get("tab");
    params.set("id", "self");
    if (tab === "roles" && legacyTab && ROLE_SUB_TABS.includes(legacyTab)) {
      // old /roles?role=scout&tab=log deep links: keep the role sub-tab, not the workspace tab
      params.set("rtab", legacyTab);
    }
    params.set("tab", tab);
    router.replace(`/w?${params.toString()}`);
  }, [router, tab]);
  return <p className="small muted">{t("workshop.redirecting")}</p>;
}
