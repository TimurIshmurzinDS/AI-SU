interface ForecastRunSummary {
  status: string;
  lead_hours: number[];
  valid_times: string[];
}

export function forecastAvailability(
  run: ForecastRunSummary | null | undefined,
  configuredHorizon: number,
  language: "ru" | "kk" | "en" = "ru",
) {
  const copy = {
    ru: { noData: "Нет данных", afterLoad: (hours: number) => `До +${hours} ч после загрузки`, pending: "Прогноз ещё не загружен. Сервис обновления погоды должен быть включён на сервере.", ready: "Готов", partial: "Неполный запуск", hours: (hours: number) => `+${hours} ч`, available: (count: number) => { const modulo100 = count % 100; const modulo10 = count % 10; const word = modulo100 >= 11 && modulo100 <= 14 ? "сроков" : modulo10 === 1 ? "срок" : modulo10 >= 2 && modulo10 <= 4 ? "срока" : "сроков"; return `Доступно ${count} ${word} прогноза.`; } },
    kk: { noData: "Дерек жоқ", afterLoad: (hours: number) => `Жүктелгеннен кейін +${hours} сағ дейін`, pending: "Болжам әлі жүктелмеген. Серверде ауа райын жаңарту сервисін қосу қажет.", ready: "Дайын", partial: "Толық емес іске қосылым", hours: (hours: number) => `+${hours} сағ`, available: (count: number) => `${count} болжам мерзімі қолжетімді.` },
    en: { noData: "No data", afterLoad: (hours: number) => `Up to +${hours} h after download`, pending: "The forecast has not been downloaded yet. Enable the weather update service on the server.", ready: "Ready", partial: "Partial run", hours: (hours: number) => `+${hours} h`, available: (count: number) => `${count} forecast steps available.` },
  }[language];
  if (!run) {
    return {
      badge: copy.noData,
      horizon: copy.afterLoad(configuredHorizon),
      detail: copy.pending,
    };
  }
  const maxLead = run.lead_hours.length ? Math.max(...run.lead_hours) : 0;
  const badge = run.status === "complete" ? copy.ready : copy.partial;
  return {
    badge,
    horizon: copy.hours(maxLead),
    detail: copy.available(run.valid_times.length),
  };
}
