export type UiLang = "ru" | "kk" | "en";

export function normalizeUiLang(language?: string | null): UiLang {
  const raw = String(language || "ru").trim().slice(0, 2).toLowerCase();
  if (raw === "kk" || raw === "kz") return "kk";
  if (raw === "en") return "en";
  return "ru";
}

/**
 * Proper pluralization for Russian (3 forms: 1, 2-4, 5-20),
 * Kazakh (invariant single form), and English (singular, plural).
 */
export function pluralize(
  count: number,
  forms: readonly [string, string, string] | readonly [string, string] | readonly [string],
  lang: UiLang = "ru",
): string {
  const abs = Math.abs(Math.trunc(Number.isFinite(count) ? count : 0));
  if (lang === "kk") {
    return forms[0];
  }
  if (lang === "en") {
    if (forms.length === 1) return forms[0];
    return abs === 1 ? forms[0] : forms[1];
  }
  // Russian / Slavic plural rules
  if (forms.length === 1) return forms[0];
  const mod100 = abs % 100;
  const mod10 = abs % 10;
  if (mod100 >= 11 && mod100 <= 14) {
    return forms[2] ?? forms[1];
  }
  if (mod10 === 1) {
    return forms[0];
  }
  if (mod10 >= 2 && mod10 <= 4) {
    return forms[1];
  }
  return forms[2] ?? forms[1];
}

export function formatCountWithNoun(
  count: number,
  formsByLang: Record<UiLang, readonly [string, string, string] | readonly [string, string] | readonly [string]>,
  lang: UiLang = "ru",
): string {
  const locale = lang === "kk" ? "kk-KZ" : lang === "en" ? "en-US" : "ru-RU";
  const noun = pluralize(count, formsByLang[lang], lang);
  return `${count.toLocaleString(locale)} ${noun}`;
}

export function formatReportsCount(count: number, lang: UiLang = "ru"): string {
  return formatCountWithNoun(
    count,
    {
      ru: ["отчёт", "отчёта", "отчётов"],
      kk: ["есеп"],
      en: ["report", "reports"],
    },
    lang,
  );
}

export function formatMonthsCount(count: number, lang: UiLang = "ru"): string {
  return formatCountWithNoun(
    count,
    {
      ru: ["месяц", "месяца", "месяцев"],
      kk: ["ай"],
      en: ["month", "months"],
    },
    lang,
  );
}

export function formatVisualsCount(count: number, lang: UiLang = "ru"): string {
  return formatCountWithNoun(
    count,
    {
      ru: ["визуализация", "визуализации", "визуализаций"],
      kk: ["визуализация"],
      en: ["visualization", "visualizations"],
    },
    lang,
  );
}

export function formatShortDate(
  value: string | Date | null | undefined,
  lang: UiLang = "ru",
): string {
  if (!value) return "—";
  if (typeof value === "string") {
    const isoDateOnly = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value.trim());
    if (isoDateOnly) {
      const [, y, m, d] = isoDateOnly;
      if (lang === "en") {
        const dt = new Date(Date.UTC(Number(y), Number(m) - 1, Number(d)));
        return dt.toLocaleDateString("en-GB", {
          day: "2-digit",
          month: "short",
          year: "numeric",
          timeZone: "UTC",
        });
      }
      return `${d}.${m}.${y}`;
    }
  }
  const parsed = value instanceof Date ? value : new Date(value);
  if (Number.isNaN(parsed.getTime())) return String(value);
  if (lang === "en") {
    return parsed.toLocaleDateString("en-GB", {
      day: "2-digit",
      month: "short",
      year: "numeric",
    });
  }
  const dd = String(parsed.getDate()).padStart(2, "0");
  const mm = String(parsed.getMonth() + 1).padStart(2, "0");
  const yyyy = parsed.getFullYear();
  return `${dd}.${mm}.${yyyy}`;
}

export function formatDateTime(
  value: string | Date | null | undefined,
  lang: UiLang = "ru",
): string {
  if (!value) return "—";
  const parsed = value instanceof Date ? value : new Date(value);
  if (Number.isNaN(parsed.getTime())) return String(value);
  if (lang === "en") {
    return parsed.toLocaleString("en-GB", {
      day: "2-digit",
      month: "short",
      year: "numeric",
      hour: "2-digit",
      minute: "2-digit",
    });
  }
  const dd = String(parsed.getDate()).padStart(2, "0");
  const mm = String(parsed.getMonth() + 1).padStart(2, "0");
  const yyyy = parsed.getFullYear();
  const hh = String(parsed.getHours()).padStart(2, "0");
  const mi = String(parsed.getMinutes()).padStart(2, "0");
  return `${dd}.${mm}.${yyyy}, ${hh}:${mi}`;
}

/**
 * Format probabilistic weather/hazard forecasts following WMO/ECMWF convention:
 * never display deterministic "100%" or "0%"; use ">99%" and "<1%" at the tails.
 */
export function formatForecastProbability(prob: number | null | undefined): string {
  if (prob == null || !Number.isFinite(prob)) return "—";
  const p = Math.max(0, Math.min(1, Number(prob)));
  if (p >= 0.99) return ">99%";
  if (p <= 0.01) return "<1%";
  return `${Math.min(99, Math.max(1, Math.round(p * 100)))}%`;
}
