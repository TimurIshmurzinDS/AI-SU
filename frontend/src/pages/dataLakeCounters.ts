export function graphCounter(value: unknown, status: "loading" | "ready" | "error", language: "ru" | "kk" | "en" = "ru"): string {
  const copy = {
    ru: { loading: "Загрузка…", unavailable: "Недоступно", locale: "ru-RU" },
    kk: { loading: "Жүктелуде…", unavailable: "Қолжетімсіз", locale: "kk-KZ" },
    en: { loading: "Loading…", unavailable: "Unavailable", locale: "en-US" },
  }[language];
  if (status === "loading") return copy.loading;
  if (status === "error") return copy.unavailable;
  const number = Number(value);
  return Number.isFinite(number) && value !== null && value !== undefined
    ? new Intl.NumberFormat(copy.locale).format(number)
    : copy.unavailable;
}
