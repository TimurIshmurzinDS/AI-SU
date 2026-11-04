import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { analyticsApi } from "../../api/analytics";

const COPY = {
  en: { title: "Economic and social scenario", intro: "Compare energy for the same explicit period. Every entered value is a user assumption; no registry values are substituted.", baseline: "Baseline energy, MWh", scenario: "Scenario energy, MWh", start: "Period start", end: "Period end", price: "Price, KZT/kWh (optional)", workplaces: "Recorded workplaces (optional)", workforceDate: "Workplace snapshot date (optional)", calculate: "Calculate economic scenario", loading: "Calculating…", note: "Price is assumed constant over this same period. Gross electricity value is not profit, GDP or welfare. Recorded workplaces are not jobs created or verified employee headcount.", change: "Energy change", grossBaseline: "Baseline gross value", grossScenario: "Scenario gross value", grossChange: "Gross value change", workplaceResult: "Recorded workplaces", missing: "Not available", gaps: "Data gaps", details: "Assumptions and evidence", assumption: "Explicit user scenario input; not a verified source observation." },
  ru: { title: "Экономический и социальный сценарий", intro: "Сравните энергию за один явно заданный период. Все введённые значения — допущения пользователя; данные реестра не подставляются.", baseline: "Базовая энергия, МВт·ч", scenario: "Энергия сценария, МВт·ч", start: "Начало периода", end: "Конец периода", price: "Цена, тенге/кВт·ч (необязательно)", workplaces: "Учтённые рабочие места (необязательно)", workforceDate: "Дата учёта рабочих мест (необязательно)", calculate: "Рассчитать экономический сценарий", loading: "Расчёт…", note: "Цена считается постоянной за этот же период. Валовая стоимость электроэнергии — не прибыль, ВВП или благосостояние. Учтённые рабочие места — не созданные места и не подтверждённая численность работников.", change: "Изменение энергии", grossBaseline: "Базовая валовая стоимость", grossScenario: "Валовая стоимость сценария", grossChange: "Изменение валовой стоимости", workplaceResult: "Учтённые рабочие места", missing: "Недоступно", gaps: "Пробелы данных", details: "Допущения и основания", assumption: "Явное допущение пользователя для сценария; не подтверждённое наблюдение." },
  kk: { title: "Экономикалық және әлеуметтік сценарий", intro: "Энергияны бір нақты кезең үшін салыстырыңыз. Барлық енгізілген мәндер — пайдаланушы жорамалдары; тізілім мәндері қолданылмайды.", baseline: "Базалық энергия, МВт·сағ", scenario: "Сценарий энергиясы, МВт·сағ", start: "Кезеңнің басы", end: "Кезеңнің соңы", price: "Баға, теңге/кВт·сағ (міндетті емес)", workplaces: "Есепке алынған жұмыс орындары (міндетті емес)", workforceDate: "Жұмыс орындарын есепке алу күні (міндетті емес)", calculate: "Экономикалық сценарийді есептеу", loading: "Есептелуде…", note: "Баға осы кезең бойы тұрақты деп есептеледі. Электр энергиясының жалпы құны пайда, ЖІӨ немесе әл-ауқат емес. Есепке алынған жұмыс орындары құрылған орындар немесе расталған қызметкерлер саны емес.", change: "Энергия өзгерісі", grossBaseline: "Базалық жалпы құн", grossScenario: "Сценарийдің жалпы құны", grossChange: "Жалпы құн өзгерісі", workplaceResult: "Есепке алынған жұмыс орындары", missing: "Қолжетімсіз", gaps: "Деректердегі олқылықтар", details: "Жорамалдар мен негіздер", assumption: "Пайдаланушының нақты сценарий жорамалы; расталған бақылау емес." },
};
const EMPTY = { baseline_generation: "", scenario_generation: "", period_start: "", period_end: "", tariff_value: "", recorded_workplaces: "", workforce_observed_at: "" };
type Outcome = { value?: number | null; baseline?: number; scenario?: number; change?: number; unit?: string };
type Result = { status: string; outcomes?: Record<string, Outcome>; gaps?: Array<{ field: string; reason: string }>; assumptions?: unknown; provenance?: unknown };

export default function ImpactScenarioForm({ entityId }: { entityId: string }) {
  const { i18n } = useTranslation();
  const language = i18n.language.split("-")[0];
  const copy = COPY[language === "ru" || language === "kk" ? language : "en"];
  const [form, setForm] = useState(EMPTY);
  const [result, setResult] = useState<Result | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const requestId = useRef(0);
  const abort = useRef<AbortController | null>(null);
  useEffect(() => () => { requestId.current += 1; abort.current?.abort(); }, []);
  function invalidate() { requestId.current += 1; abort.current?.abort(); setLoading(false); setResult(null); setError(""); }
  async function calculate(event: FormEvent) {
    event.preventDefault(); invalidate();
    const current = requestId.current;
    abort.current = new AbortController();
    const inputs: Record<string, unknown> = {};
    const evidence: Record<string, { assumption: string }> = {};
    for (const key of ["baseline_generation", "scenario_generation", "tariff_value", "recorded_workplaces"] as const) {
      if (form[key].trim()) { inputs[key] = Number(form[key]); evidence[key] = { assumption: copy.assumption }; }
    }
    for (const key of ["period_start", "period_end", "workforce_observed_at"] as const) if (form[key]) inputs[key] = form[key];
    if (form.baseline_generation || form.scenario_generation) inputs.generation_unit = "MWh";
    if (form.tariff_value) {
      inputs.currency = "KZT"; inputs.tariff_unit = "KZT/kWh";
      if (form.period_start) inputs.tariff_period_start = form.period_start;
      if (form.period_end) inputs.tariff_period_end = form.period_end;
    }
    if (form.recorded_workplaces) inputs.workplace_semantics = "RECORDED_WORKPLACES";
    inputs.evidence = evidence;
    setLoading(true);
    try {
      const response = await analyticsApi.assessImpacts({ ...(entityId ? { entity_id: entityId } : {}), inputs }, abort.current.signal);
      if (current === requestId.current) setResult(response.data);
    } catch (failure) { if (current === requestId.current) setError(failure instanceof Error ? failure.message : String(failure)); }
    finally { if (current === requestId.current) setLoading(false); }
  }
  const fields = [
    ["baseline_generation", copy.baseline, "number"], ["scenario_generation", copy.scenario, "number"],
    ["period_start", copy.start, "date"], ["period_end", copy.end, "date"],
    ["tariff_value", copy.price, "number"], ["recorded_workplaces", copy.workplaces, "number"],
    ["workforce_observed_at", copy.workforceDate, "date"],
  ] as const;
  const number = (value: unknown) => typeof value === "number" ? value.toLocaleString("en-US", { maximumFractionDigits: 6, useGrouping: false }) : copy.missing;
  const outcomes = result?.outcomes;
  return <section className="assessment-panel__scenario" data-testid="impact-scenario-form" aria-label={copy.title}>
    <h3>{copy.title}</h3><p>{copy.intro}</p>
    <form onSubmit={calculate}><div className="assessment-panel__fields">{fields.map(([key, label, type]) => <label key={key}>{label}<input type={type} min={type === "number" ? "0" : undefined} step={key === "recorded_workplaces" ? "1" : "any"} value={form[key]} onChange={event => { setForm(previous => ({ ...previous, [key]: event.target.value })); invalidate(); }} /></label>)}</div>
      <p>{copy.note}</p><button type="submit" disabled={loading}>{loading ? copy.loading : copy.calculate}</button>
    </form>
    {error && <p role="alert" className="assessment-panel__error">{error}</p>}
    {result && <div className="assessment-panel__result" data-testid="impact-scenario-result" role="status">
      <h4>{copy.title} <code>{result.status}</code></h4>
      <dl>
        {outcomes?.generation_change && <div><dt>{copy.change}</dt><dd>{number(outcomes.generation_change.value)} {outcomes.generation_change.unit}</dd></div>}
        {outcomes?.gross_energy_value && <>{(["baseline", "scenario", "change"] as const).map((key, index) => <div key={key}><dt>{[copy.grossBaseline, copy.grossScenario, copy.grossChange][index]}</dt><dd>{number(outcomes.gross_energy_value[key])} {outcomes.gross_energy_value.unit}</dd></div>)}</>}
        {outcomes?.recorded_workplaces && <div><dt>{copy.workplaceResult}</dt><dd>{number(outcomes.recorded_workplaces.value)}</dd></div>}
      </dl>
      {!!result.gaps?.length && <><h4>{copy.gaps}</h4><ul>{result.gaps.map((gap, index) => <li key={index}>{gap.field}: {gap.reason}</li>)}</ul></>}
      <details><summary>{copy.details}</summary><pre>{JSON.stringify({ assumptions: result.assumptions, provenance: result.provenance }, null, 2)}</pre></details>
    </div>}
  </section>;
}
