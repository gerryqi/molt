"use client";

import { useI18n } from "@/i18n";
import { useApi } from "@/lib/useApi";
import type { OpsResponse } from "@/lib/types";
import { Card, Empty, Notice } from "./ui";

export function OpsView() {
  const { t } = useI18n();
  const { data, loading, error, reload } = useApi<OpsResponse>("/api/v1/ops");

  const levelOf = (check: { ok: boolean; required: boolean }) => (check.ok ? "ok" : check.required ? "fail" : "warn");
  const badgeClass = (level: string) =>
    level === "ok" ? "badge badge-ok" : level === "fail" ? "badge badge-bad" : "badge badge-warn";

  return (
    <Card
      title={t("ops.title")}
      right={
        <div className="card-tools">
          {data ? (
            <span className={data.ready ? "badge badge-ok" : "badge badge-bad"}>
              {data.ready ? t("ops.ready") : t("ops.notReady")}
            </span>
          ) : null}
          <button type="button" className="btn" onClick={reload}>
            {t("common.refresh")}
          </button>
        </div>
      }
    >
      <p className="muted small">{t("ops.note")}</p>
      {error ? <Notice text={error} /> : null}
      {loading && !data ? (
        <Empty text={t("common.loading")} />
      ) : data ? (
        <>
          {data.failed.length > 0 ? (
            <div className="banner banner-bad" role="alert">
              <strong>{t("ops.failed")}</strong>
              <p className="small mono">{data.failed.join(", ")}</p>
            </div>
          ) : null}
          {data.warnings.length > 0 ? (
            <div className="banner banner-warn" role="status">
              <strong>{t("ops.warnings")}</strong>
              <p className="small mono">{data.warnings.join(", ")}</p>
            </div>
          ) : null}
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>{t("ops.col.level")}</th>
                  <th>{t("ops.col.name")}</th>
                  <th>{t("ops.col.required")}</th>
                  <th>{t("ops.col.detail")}</th>
                </tr>
              </thead>
              <tbody>
                {data.checks.map((check) => {
                  const level = levelOf(check);
                  return (
                    <tr key={check.name}>
                      <td>
                        <span className={badgeClass(level)}>{level.toUpperCase()}</span>
                      </td>
                      <td className="mono small">{check.name}</td>
                      <td>{check.required ? t("common.yes") : t("common.no")}</td>
                      <td className="small mono">{check.detail}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          <p className="muted small mono">{t("ops.footer", { product: data.product_version, api: data.schema_version })}</p>
        </>
      ) : null}
    </Card>
  );
}
