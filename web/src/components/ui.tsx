"use client";

import type { ReactNode } from "react";
import { useI18n } from "@/i18n";

export function Card({ title, right, children }: { title?: string; right?: ReactNode; children: ReactNode }) {
  return (
    <section className="card">
      {title ? (
        <div className="card-head">
          <h2 className="section-title">{title}</h2>
          {right ? <div className="card-tools">{right}</div> : null}
        </div>
      ) : null}
      {children}
    </section>
  );
}

export function Empty({ text }: { text: string }) {
  return <p className="muted small">{text}</p>;
}

export function Notice({ text }: { text: string }) {
  return (
    <p className="banner banner-bad small" role="alert">
      {text}
    </p>
  );
}

export interface PagerProps {
  total: number;
  limit: number;
  offset: number;
  onChange: (nextOffset: number) => void;
}

export function Pager({ total, limit, offset, onChange }: PagerProps) {
  const { t } = useI18n();
  if (total <= limit) {
    return <p className="muted small">{t("common.total", { total })}</p>;
  }
  const from = total === 0 ? 0 : offset + 1;
  const to = Math.min(offset + limit, total);
  return (
    <div className="pager">
      <button type="button" className="btn" disabled={offset <= 0} onClick={() => onChange(Math.max(0, offset - limit))}>
        {t("common.prev")}
      </button>
      <span className="muted small">{t("common.page", { from, to, total })}</span>
      <button
        type="button"
        className="btn"
        disabled={offset + limit >= total}
        onClick={() => onChange(offset + limit)}
      >
        {t("common.next")}
      </button>
    </div>
  );
}

export function StatusBadge({ status, prefix }: { status: string; prefix: string }) {
  const { t } = useI18n();
  const key = `${prefix}.${status}`;
  const translated = t(key);
  const label = translated === key ? status : translated;
  const tone =
    status === "deployed" || status === "merged" || status === "done"
      ? "badge badge-ok"
      : status === "failed" || status === "rejected" || status === "blocked" || status === "deploy_failed"
        ? "badge badge-bad"
        : status === "building" || status === "leased" || status === "queued" || status === "proposed"
          ? "badge badge-warn"
          : "badge badge-muted";
  return <span className={tone}>{label}</span>;
}
