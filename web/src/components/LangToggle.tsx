"use client";

import { useI18n, type Lang } from "@/i18n";

const OPTIONS: { value: Lang; key: string }[] = [
  { value: "zh-CN", key: "app.lang.zh" },
  { value: "en", key: "app.lang.en" },
];

export function LangToggle() {
  const { lang, setLang, t } = useI18n();
  return (
    <div className="lang-toggle" role="group" aria-label={t("app.lang.label")}>
      {OPTIONS.map((option) => (
        <button
          key={option.value}
          type="button"
          className={option.value === lang ? "lang-btn active" : "lang-btn"}
          aria-pressed={option.value === lang}
          onClick={() => setLang(option.value)}
        >
          {t(option.key)}
        </button>
      ))}
    </div>
  );
}
