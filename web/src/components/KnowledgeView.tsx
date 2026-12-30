"use client";

import { useMemo } from "react";
import { useI18n } from "@/i18n";
import { useApi } from "@/lib/useApi";
import { useUrlParams } from "@/lib/useUrlParams";
import { formatDateTime } from "@/lib/format";
import type { KnowledgeResponse } from "@/lib/types";
import { Card, Empty, Notice, Pager } from "./ui";

const PAGE_SIZE = 15;

function trustClass(trust: string, promptSafe: boolean): string {
  if (!promptSafe) return "badge badge-warn";
  if (trust === "operator" || trust === "internal_verified") return "badge badge-ok";
  return "badge badge-muted";
}

export function KnowledgeView({ workspace }: { workspace?: string } = {}) {
  const { t } = useI18n();
  const [params, update] = useUrlParams();
  const kind = params.get("kind") ?? "";
  const offset = Math.max(0, Number(params.get("offset") ?? "0") || 0);

  const path = useMemo(() => {
    const search = new URLSearchParams();
    search.set("limit", String(PAGE_SIZE));
    search.set("offset", String(offset));
    if (kind) search.set("kind", kind);
    if (workspace) search.set("workspace", workspace);
    return `/api/v1/knowledge?${search.toString()}`;
  }, [kind, offset, workspace]);
  const { data, loading, error, reload } = useApi<KnowledgeResponse>(path);

  return (
    <Card
      title={t("knowledge.title")}
      right={
        <button type="button" className="btn" onClick={reload}>
          {t("common.refresh")}
        </button>
      }
    >
      <div className="toolbar">
        <div className="chip-row">
          <button
            type="button"
            className={kind === "" ? "filter-chip active" : "filter-chip"}
            onClick={() => update({ kind: null, offset: null })}
          >
            {t("common.all")}
          </button>
          {(data?.kinds ?? []).map((item) => (
            <button
              key={item.kind}
              type="button"
              className={kind === item.kind ? "filter-chip active" : "filter-chip"}
              onClick={() => update({ kind: item.kind, offset: null })}
            >
              {t(`knowledge.kind.${item.kind}`) === `knowledge.kind.${item.kind}`
                ? item.kind
                : t(`knowledge.kind.${item.kind}`)}{" "}
              {item.count}
            </button>
          ))}
        </div>
      </div>
      {error ? <Notice text={error} /> : null}
      {loading && !data ? (
        <Empty text={t("common.loading")} />
      ) : !data || data.items.length === 0 ? (
        <Empty text={t("knowledge.empty")} />
      ) : (
        <div className="grid gap-4">
          {data.items.map((item) => (
            <article className="card inner-card" key={item.id}>
              <div className="role-head">
                <span className="badge badge-muted">
                  {t(`knowledge.kind.${item.kind}`) === `knowledge.kind.${item.kind}` ? item.kind : t(`knowledge.kind.${item.kind}`)}
                </span>
                <span className={trustClass(item.trust, item.prompt_safe)}>
                  {t(`knowledge.trust.${item.trust}`) === `knowledge.trust.${item.trust}` ? item.trust : t(`knowledge.trust.${item.trust}`)}
                </span>
                {item.decay_state && item.decay_state !== "fresh" ? (
                  <span className="badge badge-warn">
                    {t(`knowledge.decay.${item.decay_state}`) === `knowledge.decay.${item.decay_state}`
                      ? item.decay_state
                      : t(`knowledge.decay.${item.decay_state}`)}
                  </span>
                ) : null}
                {item.conflict_open ? (
                  <span className="badge badge-warn">
                    {t("knowledge.conflict", { count: item.conflict_open })}
                  </span>
                ) : null}
                {item.expires_at ? (
                  <span className="muted small mono">
                    {t("knowledge.expires")} {formatDateTime(item.expires_at)}
                  </span>
                ) : null}
                <span className="muted small mono">{formatDateTime(item.created_at)}</span>
              </div>
              <p className="prewrap">{item.content}</p>
              <p className="muted small mono">
                {item.source}
                {item.refs ? ` · ${item.refs}` : ""}
                {item.sha256 ? ` · sha256:${item.sha256.slice(0, 12)}` : ""}
              </p>
            </article>
          ))}
        </div>
      )}
      {data ? (
        <Pager
          total={data.total}
          limit={data.limit}
          offset={data.offset}
          onChange={(next) => update({ offset: next || null })}
        />
      ) : null}
    </Card>
  );
}
