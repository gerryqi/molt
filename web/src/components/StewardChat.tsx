"use client";

import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { useI18n } from "@/i18n";
import { fetchApi, sendJson } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import type { ChatMessage, ChatResponse, ChatSendResponse } from "@/lib/types";

export function StewardChat() {
  const { t } = useI18n();
  const [open, setOpen] = useState(false);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [content, setContent] = useState("");
  const [createRequirement, setCreateRequirement] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const listRef = useRef<HTMLDivElement | null>(null);

  const load = useCallback(async () => {
    try {
      const data = await fetchApi<ChatResponse>("/api/v1/chat");
      setMessages(data.messages ?? []);
      setError("");
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }, []);

  useEffect(() => {
    if (open) void load();
  }, [open, load]);

  useEffect(() => {
    if (listRef.current) listRef.current.scrollTop = listRef.current.scrollHeight;
  }, [messages]);

  const send = async (event: FormEvent) => {
    event.preventDefault();
    if (busy || !content.trim()) return;
    setBusy(true);
    setError("");
    try {
      const data = await sendJson<ChatSendResponse>("/api/v1/chat", {
        content: content.trim(),
        create_requirement: createRequirement,
      });
      setMessages((prev) => [...prev, ...data.messages]);
      setContent("");
      setCreateRequirement(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  if (!open) {
    return (
      <button type="button" className="chat-fab" onClick={() => setOpen(true)} aria-label={t("chat.open")}>
        {t("chat.open")}
      </button>
    );
  }

  return (
    <div className="chat-panel" role="dialog" aria-modal="false" aria-label={t("chat.title")}>
      <div className="chat-head">
        <div>
          <strong>{t("chat.title")}</strong>
          <p className="muted small">{t("chat.subtitle")}</p>
        </div>
        <button type="button" className="btn" onClick={() => setOpen(false)} aria-label={t("common.close")}>
          {t("common.close")}
        </button>
      </div>
      {error ? (
        <p className="notice notice-bad" role="alert">
          {error}
        </p>
      ) : null}
      <div className="chat-messages" ref={listRef}>
        {messages.length === 0 ? <p className="muted small">{t("chat.empty")}</p> : null}
        {messages.map((message) => (
          <div key={message.id} className={message.role === "user" ? "chat-msg chat-msg-user" : "chat-msg chat-msg-steward"}>
            <div className="chat-meta">
              <span className="strong">{message.role === "user" ? message.username || "user" : t("chat.steward")}</span>
              <span className="muted small">{formatDateTime(message.ts)}</span>
            </div>
            <p className="chat-text">{message.content}</p>
            {message.req_id ? <p className="small mono">{t("chat.requirementRef")}: {message.req_id}</p> : null}
          </div>
        ))}
      </div>
      <form className="chat-form" onSubmit={send}>
        <textarea
          className="input chat-input"
          value={content}
          placeholder={t("chat.placeholder")}
          rows={2}
          onChange={(event) => setContent(event.target.value)}
        />
        <label className="checkbox-row">
          <input
            type="checkbox"
            checked={createRequirement}
            onChange={(event) => setCreateRequirement(event.target.checked)}
          />
          <span>{t("chat.createRequirement")}</span>
        </label>
        <button type="submit" className="btn btn-primary" disabled={busy || !content.trim()}>
          {busy ? t("chat.sending") : t("chat.send")}
        </button>
      </form>
    </div>
  );
}
