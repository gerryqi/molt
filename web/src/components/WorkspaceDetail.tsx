"use client";

import Link from "next/link";
import { useI18n } from "@/i18n";
import { useApi } from "@/lib/useApi";
import { useUrlParams } from "@/lib/useUrlParams";
import type { WorkspaceListResponse } from "@/lib/types";

import { Card, Empty, Notice } from "@/components/ui";
import { EventsView } from "./EventsView";
import { FeaturesView } from "./FeaturesView";
import { KnowledgeView } from "./KnowledgeView";
import { RequirementsView } from "./RequirementsView";
import { RolesView } from "./RolesView";
import { SeedView } from "./SeedView";
import { SourcesView } from "./SourcesView";
import { TasksView } from "./TasksView";
import { VersionsView } from "./VersionsView";

const TABS = [
  "overview",
  "seed",
  "sources",
  "roles",
  "requirements",
  "features",
  "knowledge",
  "tasks",
  "versions",
  "events",
] as const;

type TabKey = (typeof TABS)[number];

export function WorkspaceDetail() {
  const [params, update] = useUrlParams();
  const wid = decodeURIComponent(String(params.get("id") || "self"));
  const tabParam = String(params.get("tab") || "overview");
  const tab: TabKey = (TABS as readonly string[]).includes(tabParam) ? (tabParam as TabKey) : "overview";
  const setTab = (next: TabKey) => update({ tab: next });
  const { t } = useI18n();
  const { data, loading, error } = useApi<WorkspaceListResponse>("/api/v1/workspaces");
  const item = data?.items.find((i) => i.profile_id === wid);

  return (
    <div>
      <p className="small muted" style={{ marginBottom: 8 }}>
        <Link href="/workshop">{t("workshop.title")}</Link> / {item?.name ?? wid}
      </p>
      {error ? <Notice text={error} /> : null}
      {loading && !data ? <Empty text={t("common.loading")} /> : null}
      {!item && data ? <Notice text={t("workshop.notFound", { id: wid })} /> : null}
      {item ? (
        <div>
          <Card
            title={`${item.name} · ${wid}`}
            right={<span className="badge badge-muted">{item.mode === "self" ? t("workshop.kind.host") : t("workshop.kind.nova")}</span>}
          >
            <div className="chip-row" style={{ gap: 2, flexWrap: "wrap" }}>
              {TABS.map((key) => (
                <button
                  key={key}
                  type="button"
                  className={key === tab ? "btn btn-primary" : "btn"}
                  onClick={() => setTab(key)}
                >
                  {t(`workshop.tab.${key}`)}
                </button>
              ))}
            </div>
          </Card>

          {tab === "overview" ? (
            <Card title={t("workshop.tab.overview")}>
              <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(130px, 1fr))", gap: 10 }}>
                {(
                  [
                    [t("workshop.kpi.total"), String(Object.values(item.requirements ?? {}).reduce((a, b) => a + b, 0))],
                    [t("status.proposed"), String((item.requirements ?? {}).proposed ?? 0)],
                    [t("status.building"), String((item.requirements ?? {}).building ?? 0)],
                    [t("status.deployed"), String((item.requirements ?? {}).deployed ?? 0)],
                    [t("workshop.kpi.tasks"), String(item.open_tasks ?? 0)],
                    [
                      t("workshop.kpi.llm"),
                      `${item.today_llm ?? 0} / ${
                        item.llm_quota && item.llm_quota > 0
                          ? item.llm_quota
                          : data?.budget?.global_max && data.budget.global_max > 0
                            ? data.budget.global_max
                            : "∞"
                      }`,
                    ],
                    [t("workshop.kpi.head"), item.head || "—"],
                    [t("workshop.kpi.state"), item.alive ? t("workshop.running") : t("workshop.stopped")],
                  ] as [string, string][]
                ).map(([label, value]) => (
                  <div key={label} style={{ border: "1px solid var(--line, #e2e8f0)", borderRadius: 8, padding: "8px 10px" }}>
                    <div className="small muted">{label}</div>
                    <div style={{ fontSize: 18, fontWeight: 600 }}>{value}</div>
                  </div>
                ))}
              </div>
            </Card>
          ) : null}
          {tab === "seed" ? <SeedView workspace={wid} /> : null}
          {tab === "sources" ? <SourcesView workspace={wid} /> : null}
          {tab === "roles" ? <RolesView workspace={wid} /> : null}
          {tab === "requirements" ? <RequirementsView workspace={wid} /> : null}
          {tab === "features" ? <FeaturesView workspace={wid} /> : null}
          {tab === "knowledge" ? <KnowledgeView workspace={wid} /> : null}
          {tab === "tasks" ? <TasksView workspace={wid} /> : null}
          {tab === "versions" ? <VersionsView workspace={wid} /> : null}
          {tab === "events" ? <EventsView workspace={wid} /> : null}
        </div>
      ) : null}
    </div>
  );
}
