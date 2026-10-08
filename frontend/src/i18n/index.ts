import i18n from "i18next";
import { initReactI18next } from "react-i18next";

import en from "./locales/en";
import kk from "./locales/kk";
import ru from "./locales/ru";

export type AppLanguage = "ru" | "kk" | "en";

type WidenStrings<T> = T extends string
  ? string
  : T extends Record<string, unknown>
    ? { [K in keyof T]: WidenStrings<T[K]> }
    : T;

type TranslationSchema = WidenStrings<typeof ru>;

const resources: Record<AppLanguage, { translation: TranslationSchema }> = {
  ru: { translation: ru },
  kk: { translation: kk },
  en: { translation: en },
};

export const supportedLanguages: {
  code: AppLanguage;
  label: string;
  shortLabel: string;
}[] = [
  {
    code: "ru",
    label: "Русский",
    shortLabel: "RU",
  },
  {
    code: "kk",
    label: "Қазақша",
    shortLabel: "KK",
  },
  {
    code: "en",
    label: "English",
    shortLabel: "EN",
  },
];

function getInitialLanguage(): AppLanguage {
  const saved = localStorage.getItem("language");

  if (
    saved === "ru" ||
    saved === "kk" ||
    saved === "en"
  ) {
    return saved;
  }

  const browserLanguage =
    navigator.language
      ?.toLowerCase()
      .split("-")[0];

  if (browserLanguage === "kk") {
    return "kk";
  }

  if (browserLanguage === "en") {
    return "en";
  }

  return "ru";
}

const initialLanguage = getInitialLanguage();
document.documentElement.lang = initialLanguage;

void i18n
  .use(initReactI18next)
  .init({
    resources,

    lng: initialLanguage,

    fallbackLng: "ru",

    interpolation: {
      escapeValue: false,
    },

    returnNull: false,
  });

i18n.on(
  "languageChanged",
  (language) => {
    if (
      language === "ru" ||
      language === "kk" ||
      language === "en"
    ) {
      localStorage.setItem(
        "language",
        language
      );

      document.documentElement.lang =
        language;
    }
  }
);

export default i18n;
