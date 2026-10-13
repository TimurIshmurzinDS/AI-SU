import { useState } from "react";
import { useTranslation } from "react-i18next";

import { updateSettings } from "../api/account";
import { useAuth } from "../auth/AuthContext";
import type { AppLanguage } from "../i18n";

interface Props {
  compact?: boolean;
}

const LANGUAGES: {
  code: AppLanguage;
  label: string;
}[] = [
  {
    code: "ru",
    label: "RU",
  },
  {
    code: "kk",
    label: "KK",
  },
  {
    code: "en",
    label: "EN",
  },
];

export default function LanguageSwitcher({
  compact = false,
}: Props) {
  const { i18n } = useTranslation();
  const { isAuthenticated } = useAuth();

  const [changing, setChanging] =
    useState(false);

  const currentLanguage: AppLanguage =
    i18n.resolvedLanguage === "kk"
      ? "kk"
      : i18n.resolvedLanguage === "en"
        ? "en"
        : "ru";

  async function handleLanguageChange(
    language: AppLanguage
  ) {
    if (
      changing ||
      language === currentLanguage
    ) {
      return;
    }

    setChanging(true);

    try {
      /*
       * 1. Меняем интерфейс немедленно.
       */
      await i18n.changeLanguage(language);

      /*
       * 2. Сохраняем локально.
       */
      localStorage.setItem(
        "language",
        language
      );

      document.documentElement.lang =
        language;

      /*
       * 3. Если пользователь уже авторизован —
       *    сохраняем язык в PostgreSQL.
       */
      if (isAuthenticated) {
        try {
          await updateSettings({
            language,
          });
        } catch (error) {
          /*
           * Интерфейс не откатываем.
           * Даже если backend временно недоступен,
           * пользователь продолжит работать
           * на выбранном языке.
           */
          console.error(
            "Failed to persist language:",
            error
          );
        }
      }
    } finally {
      setChanging(false);
    }
  }

  return (
    <div
      className={
        compact
          ? "language-segment language-segment-compact"
          : "language-segment"
      }
      aria-label="Language selector"
    >
      {LANGUAGES.map((item) => {
        const active =
          currentLanguage === item.code;

        return (
          <button
            key={item.code}
            type="button"
            disabled={changing}
            className={
              active
                ? "language-segment-button language-segment-button-active"
                : "language-segment-button"
            }
            onClick={() => {
              void handleLanguageChange(
                item.code
              );
            }}
          >
            {item.label}
          </button>
        );
      })}
    </div>
  );
}
