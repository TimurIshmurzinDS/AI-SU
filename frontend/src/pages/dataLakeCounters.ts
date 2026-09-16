export function graphCounter(value: unknown, status: "loading" | "ready" | "error"): string {
  if (status === "loading") return "Загрузка…";
  if (status === "error") return "Недоступно";
  const number = Number(value);
  return Number.isFinite(number) && value !== null && value !== undefined
    ? new Intl.NumberFormat("ru-RU").format(number)
    : "Недоступно";
}
