import {
  useEffect,
} from "react";

import {
  useTranslation,
} from "react-i18next";

import {
  getSettings,
} from "../api/account";

import {
  useAuth,
} from "../auth/AuthContext";


export default function LanguageSync() {
  const {
    user,
    loading,
  } = useAuth();

  const {
    i18n,
  } = useTranslation();


  useEffect(() => {
    if (
      loading ||
      !user
    ) {
      return;
    }

    let cancelled = false;

    async function syncLanguage() {
      try {
        const settings =
          await getSettings();

        if (!cancelled) {
          await i18n.changeLanguage(
            settings.language
          );
        }
      } catch {
        // Local language remains active
        // if settings endpoint is unavailable.
      }
    }

    void syncLanguage();

    return () => {
      cancelled = true;
    };
  }, [
    user,
    loading,
    i18n,
  ]);


  return null;
}
