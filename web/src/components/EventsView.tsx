"use client";

import { useCallback, useEffect, useState } from "react";
import { useI18n } from "@/i18n";
import { fetchApi } from "@/lib/api";
import { useUrlParams } from "@/lib/useUrlParams";
import { formatDateTime, prettyDetails } from "@/lib/format";
import type { EventsResponse } from "@/lib/types";
import { Card, Empty, Notice } from "./ui";

const LIMIT = 40;

export function EventsView({ workspace }: { workspace?: string } = {}) {
  const { t } = useI18n();
  const [params, update] = useUrlParams();
  const actor = params.get("actor") ?? "";
  const action = params.get("action") ?? "";
  const entity = params.get("entity") ?? "";
  const [actionDraft, setActionDraft] = useState("");
  const [entityDraft, setEntityDraft] = useState("");
  const [data, setData] = useState<EventsResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [expanded, setExpanded] = useState<number | null>(null);

  const query = useCallback(
    (extra: Record<string, string | number>) => {
      const search = new URLSearchParams();
      search.set("limit", String(LIMIT));
      if (actor) search.set("actor", actor);
      if (action) search.set("action", action);
      if (entity) search.set("entity", entity);
      if (workspace) search.set("workspace", workspace);
      for (const [key, value] of Object.entries(extra)) search.set(key, String(value));
      return `/api/v1/events?${search.toString()}`;
    },
    [actor, action, entity, workspace],
  );

  const loadFirst = useCallback(async () => {
    setLoading(true);
    try {
      const response = await fetchApi<EventsResponse>(query({}));
      setData(response);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  }, [query]);

  useEffect(() => {
    void loadFirst();
  }, [loadFirst]);

  const loadOlder = async () => {
    if (!data?.next_before_id) return;
    setLoading(true);
    try {
      const response = await fetchApi<EventsResponse>(query({ before_id: data.next_before_id }));
      setData({
        ...response,
        latest_id: Math.max(response.latest_id, data.latest_id),
        items: [...data.items, ...response.items],
      });
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  };

  const loadNewer = async () => {
    if (!data) return;
    setLoading(true);
    try {
      const response = await fetchApi<EventsResponse>(query({ after_id: data.latest_id }));
      if (response.items.length > 0) {
        setData({
          ...data,
          latest_id: Math.max(response.latest_id, data.latest_id),
          items: [...response.items, ...data.items],
          actors: response.actors,
        });
      } else {
        setData({ ...data, latest_id: response.latest_id, actors: response.actors });
      }
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  };

  const actionLabel = (value: string) => {
    const key = `events.action.${value}`;
    const translated = t(key);
    return translated === key ? value : translated;
  };

  return (
    <Card
      title={t("events.title")}
      right={
        <span className="muted small mono">{data ? t("events.latestId", { id: data.latest_id }) : ""}</span>
      }
    >
      <div className="toolbar">
        <select
          className="select"
          value={actor}
          aria-label={t("events.filter.actor")}
          onChange={(event) => update({ actor: event.target.value || null })}
        >
          <option value="">{t("common.all")} ({t("events.filter.actor")})</option>
          {(data?.actors ?? []).map((item) => (
            <option key={item.actor} value={item.actor}>
              {item.actor} ({item.count})
            </option>
          ))}
        </select>
        <form
          className="inline-form"
          onSubmit={(event) => {
            event.preventDefault();
            update({ action: actionDraft || null, entity: entityDraft || null });
          }}
        >
          <input
            className="input"
            placeholder={t("events.filter.actionPlaceholder")}
            value={actionDraft}
            onChange={(event) => setActionDraft(event.target.value)}
          />
          <input
            className="input"
            placeholder={t("events.filter.entityPlaceholder")}
            value={entityDraft}
            onChange={(event) => setEntityDraft(event.target.value)}
          />
          <button type="submit" className="btn">
            {t("common.search")}
          </button>
          {actor || action || entity ? (
            <button
              type="button"
              className="btn"
              onClick={() => {
                setActionDraft("");
                setEntityDraft("");
                update({ actor: null, action: null, entity: null });
              }}
            >
              {t("common.reset")}
            </button>
          ) : null}
        </form>
        <button type="button" className="btn" onClick={() => void loadFirst()}>
          {t("events.refresh")}
        </button>
        <button type="button" className="btn" onClick={() => void loadNewer()} disabled={loading || !data}>
          {t("events.loadNewer")}
        </button>
      </div>

      {error ? <Notice text={error} /> : null}
      {loading && !data ? (
        <Empty text={t("common.loading")} />
      ) : !data || data.items.length === 0 ? (
        <Empty text={t("events.empty")} />
      ) : (
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>{t("events.col.id")}</th>
                <th>{t("events.col.time")}</th>
                <th>{t("events.col.actor")}</th>
                <th>{t("events.col.action")}</th>
                <th>{t("events.col.entity")}</th>
                <th>{t("events.col.details")}</th>
              </tr>
            </thead>
            <tbody>
              {data.items.map((event) => (
                <EventRow
                  key={event.id}
                  event={event}
                  actionLabel={actionLabel}
                  expanded={expanded === event.id}
                  onToggle={() => setExpanded(expanded === event.id ? null : event.id)}
                />
              ))}
            </tbody>
          </table>
        </div>
      )}

      <div className="pager">
        <button
          type="button"
          className="btn"
          disabled={loading || !data?.next_before_id}
          onClick={() => void loadOlder()}
        >
          {t("events.loadOlder")}
        </button>
        <span className="muted small">
          {data ? t("events.loaded", { count: data.items.length }) : ""}
        </span>
      </div>
    </Card>
  );
}

function EventRow({
  event,
  actionLabel,
  expanded,
  onToggle,
}: {
  event: { id: number; ts: string; actor: string; action: string; entity: string; details: string };
  actionLabel: (value: string) => string;
  expanded: boolean;
  onToggle: () => void;
}) {
  const { t } = useI18n();
  return (
    <>
      <tr>
        <td className="mono muted">{event.id}</td>
        <td className="mono small">{formatDateTime(event.ts)}</td>
        <td>{event.actor}</td>
        <td>
          <span className="mono">{actionLabel(event.action)}</span>
        </td>
        <td className="mono small">{event.entity}</td>
        <td>
          <button type="button" className="link-btn small" onClick={onToggle}>
            {expanded ? t("common.close") : t("common.details")}
          </button>
        </td>
      </tr>
      {expanded ? (
        <tr>
          <td colSpan={6}>
            <pre className="code">{prettyDetails(event.details) || "—"}</pre>
          </td>
        </tr>
      ) : null}
    </>
  );
}
