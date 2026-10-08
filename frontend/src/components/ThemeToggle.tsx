
import {
  Moon,
  Sun,
} from "lucide-react";

import {
  useEffect,
  useState,
} from "react";
import { useTranslation } from "react-i18next";


type Theme =
  | "light"
  | "dark";


function readTheme(): Theme {
  const attr =
    document.documentElement
      .getAttribute(
        "data-theme"
      );

  if (
    attr === "light"
    || attr === "dark"
  ) {
    return attr;
  }

  const stored =
    localStorage.getItem(
      "theme"
    );

  if (
    stored === "light"
    || stored === "dark"
  ) {
    return stored;
  }

  return window.matchMedia(
    "(prefers-color-scheme: dark)"
  ).matches
    ? "dark"
    : "light";
}


function applyTheme(
  theme: Theme,
) {
  document.documentElement
    .setAttribute(
      "data-theme",
      theme,
    );

  localStorage.setItem(
    "theme",
    theme,
  );

  window.dispatchEvent(
    new CustomEvent(
      "ai-energy-theme-change",
      {
        detail: {
          theme,
        },
      },
    ),
  );
}


const initialTheme = readTheme();
document.documentElement.setAttribute(
  "data-theme",
  initialTheme,
);


export default function ThemeToggle() {
  const { t } = useTranslation();
  const [
    theme,
    setTheme,
  ] = useState<Theme>(initialTheme);

  useEffect(() => {
    const sync = () => {
      setTheme(
        readTheme()
      );
    };

    const observer =
      new MutationObserver(
        sync
      );

    observer.observe(
      document.documentElement,
      {
        attributes: true,
        attributeFilter: [
          "data-theme",
        ],
      },
    );

    window.addEventListener(
      "ai-energy-theme-change",
      sync,
    );

    window.addEventListener(
      "storage",
      sync,
    );

    sync();

    return () => {
      observer.disconnect();

      window.removeEventListener(
        "ai-energy-theme-change",
        sync,
      );

      window.removeEventListener(
        "storage",
        sync,
      );
    };
  }, []);

  const nextTheme: Theme =
    theme === "dark"
      ? "light"
      : "dark";

  return (
    <button
      type="button"
      className="theme-toggle"
      aria-label={
        nextTheme === "dark"
          ? t("themeToggle.enableDark")
          : t("themeToggle.enableLight")
      }
      title={
        nextTheme === "dark"
          ? t("themeToggle.dark")
          : t("themeToggle.light")
      }
      onClick={() => {
        applyTheme(
          nextTheme
        );

        setTheme(
          nextTheme
        );
      }}
    >
      {theme === "dark" ? (
        <Sun
          size={18}
          strokeWidth={1.8}
        />
      ) : (
        <Moon
          size={18}
          strokeWidth={1.8}
        />
      )}
    </button>
  );
}
