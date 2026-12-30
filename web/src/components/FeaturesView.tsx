"use client";

import { useI18n } from "@/i18n";
import { useApi } from "@/lib/useApi";
import type { FeaturesResponse } from "@/lib/types";
import { Card, Empty, Notice, StatusBadge } from "./ui";

export function FeaturesView({ workspace }: { workspace?: string } = {}) {
  const { t } = useI18n();
  const path = workspace ? `/api/v1/features?workspace=${encodeURIComponent(workspace)}` : "/api/v1/features";
  const { data, loading, error, reload } = useApi<FeaturesResponse>(path);
  return (
    <Card
      title={t("features.title")}
      right={
        <button type="button" className="btn" onClick={reload}>
          {t("common.refresh")}
        </button>
      }
    >
      {error ? <Notice text={error} /> : null}
      {loading && !data ? (
        <Empty text={t("common.loading")} />
      ) : !data || data.items.length === 0 ? (
        <Empty text={t("features.empty")} />
      ) : (
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>{t("features.col.id")}</th>
                <th>{t("features.col.title")}</th>
                <th>{t("features.col.status")}</th>
                <th>{t("features.col.deps")}</th>
                <th>{t("features.col.acceptance")}</th>
                <th>{t("features.col.requirements")}</th>
              </tr>
            </thead>
            <tbody>
              {data.items.map((node) => (
                <tr key={node.id}>
                  <td className="mono" style={{ paddingLeft: 8 + node.depth * 18 }}>
                    {node.id}
                  </td>
                  <td>{node.title}</td>
                  <td>
                    <StatusBadge status={node.status} prefix="status" />
                  </td>
                  <td className="mono small">{node.deps.length ? node.deps.join(", ") : "—"}</td>
                  <td>{node.acceptance.length}</td>
                  <td>
                    {node.requirements.length ? (
                      <div className="chip-row">
                        {node.requirements.map((reqId) => (
                          <a key={reqId} className="chip mono small" href={`/requirements?req=${encodeURIComponent(reqId)}`}>
                            {reqId}
                          </a>
                        ))}
                      </div>
                    ) : (
                      "—"
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  );
}
