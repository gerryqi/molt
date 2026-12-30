"use client";

import { useEffect, useState } from "react";
import { useI18n } from "@/i18n";

type Theme = "light" | "dark";
const STORAGE_KEY = "molt-theme";

export function ThemeToggle() {
  const { t } = useI18n();
  const [theme, setTheme] = useState<Theme>("light");

  useEffect(() => {
    const stored = window.localStorage.getItem(STORAGE_KEY);
    const next: Theme = stored === "dark" ? "dark" : "light";
    setTheme(next);
    document.documentElement.classList.toggle("dark", next === "dark");
  }, []);

  const toggle = () => {
    const next: Theme = theme === "dark" ? "light" : "dark";
    setTheme(next);
    window.localStorage.setItem(STORAGE_KEY, next);
    document.documentElement.classList.toggle("dark", next === "dark");
  };

  return (
    <button type="button" className="pill-btn" onClick={toggle} aria-label={t("app.theme.label")}>
      {theme === "dark" ? t("app.theme.light") : t("app.theme.dark")}
    </button>
  );
}
