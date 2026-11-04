import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { analyticsApi } from "../../api/analytics";
import { DataTable, DataTableBody, DataTableCell, DataTableHead, DataTableHeader, DataTableRow } from "../../components/ui/DataTable";
import "./AssessmentPanel.css";
import ImpactScenarioForm from "./ImpactScenarioForm";

const COPY = {
  en: {
    title: "Linked evidence and hydropower scenarios", intro: "Inspect the plant’s sources and data gaps, then calculate an explicit operating scenario.",
    plant: "Hydropower plant", choose: "Select a plant", loading: "Loading…", retry: "Retry", empty: "No hydropower plants are available.",
    evidence: "Entity evidence", records: "Records", relations: "Relations", sources: "Sources", gaps: "Data gaps and limitations", none: "No records available", details: "Source details", metric: "Metric", value: "Value", unit: "Unit", period: "Period", missing: "Unspecified", from: "From", relation: "Relation", to: "To", basis: "Basis", partial: "Some evidence is unavailable or the response is bounded. Review coverage and gaps.",
    scenario: "Hydropower scenario", scenarioNote: "Enter turbine flow and net head explicitly. River gauge readings and long-term discharge estimates are not automatically used as turbine flow.",
    flow: "Turbine flow, m³/s", head: "Net head, m", efficiency: "Efficiency, 0–1", duration: "Duration, hours (optional)", calculate: "Calculate scenario", calculating: "Calculating…", result: "Scenario result", power: "Power, MW", energy: "Energy, MWh", noDuration: "Supply duration to calculate energy.", disclaimer: "Hypothetical constant operating point. This is not observed generation, a forecast or a causal impact estimate. Input uncertainty is not quantified.", assumptions: "Calculation assumptions and references", noncausal: "Relations describe evidence links; a shared river does not establish turbine flow or causal impact.", error: "Unable to load assessment", unselected: "Select a plant to inspect its evidence. Scenario inputs remain your explicit assumptions.", coverage: "Coverage details", relationDetails: "Relation evidence", reference: "Reference",
  },
  ru: {
    title: "Связанные данные и сценарии гидроэнергетики", intro: "Изучите источники и пробелы в данных ГЭС, затем рассчитайте явно заданный режим работы.",
    plant: "Гидроэлектростанция", choose: "Выберите ГЭС", loading: "Загрузка…", retry: "Повторить", empty: "Доступных ГЭС нет.",
    evidence: "Данные объекта", records: "Записи", relations: "Связи", sources: "Источники", gaps: "Пробелы и ограничения данных", none: "Нет доступных записей", details: "Сведения об источнике", metric: "Показатель", value: "Значение", unit: "Единица", period: "Период", missing: "Не указано", from: "Откуда", relation: "Связь", to: "Куда", basis: "Основание", partial: "Часть данных недоступна или выборка ограничена. Проверьте охват и пробелы.",
    scenario: "Сценарий гидроэнергетики", scenarioNote: "Явно задайте расход через турбины и полезный напор. Показания гидропоста и многолетний расход реки не подставляются как расход через турбины.",
    flow: "Расход через турбины, м³/с", head: "Полезный напор, м", efficiency: "КПД, 0–1", duration: "Длительность, часы (необязательно)", calculate: "Рассчитать сценарий", calculating: "Расчёт…", result: "Результат сценария", power: "Мощность, МВт", energy: "Энергия, МВт·ч", noDuration: "Для расчёта энергии укажите длительность.", disclaimer: "Гипотетический постоянный режим. Это не наблюдаемая выработка, прогноз или оценка причинного влияния. Неопределённость входных данных не оценена.", assumptions: "Допущения расчёта и источники", noncausal: "Связи показывают происхождение данных; общая река не подтверждает расход через турбины или причинное влияние.", error: "Не удалось загрузить оценку", unselected: "Выберите ГЭС для просмотра данных. Значения сценария остаются вашими явными допущениями.", coverage: "Подробности охвата", relationDetails: "Основание связи", reference: "Источник",
  },
  kk: {
    title: "Байланысты деректер және гидроэнергетика сценарийлері", intro: "СЭС дереккөздері мен деректердегі олқылықтарды қарап, нақты берілген жұмыс режимін есептеңіз.",
    plant: "Су электр станциясы", choose: "СЭС таңдаңыз", loading: "Жүктелуде…", retry: "Қайталау", empty: "Қолжетімді СЭС жоқ.",
    evidence: "Нысан деректері", records: "Жазбалар", relations: "Байланыстар", sources: "Дереккөздер", gaps: "Деректердегі олқылықтар мен шектеулер", none: "Қолжетімді жазба жоқ", details: "Дереккөз мәліметтері", metric: "Көрсеткіш", value: "Мән", unit: "Бірлік", period: "Кезең", missing: "Көрсетілмеген", from: "Қайдан", relation: "Байланыс", to: "Қайда", basis: "Негіз", partial: "Кейбір деректер қолжетімсіз немесе іріктеу шектеулі. Қамту мен олқылықтарды тексеріңіз.",
    scenario: "Гидроэнергетика сценарийі", scenarioNote: "Турбина арқылы су шығыны мен пайдалы арынды нақты беріңіз. Гидробекет өлшемдері мен көпжылдық өзен ағыны автоматты түрде қолданылмайды.",
    flow: "Турбина арқылы су шығыны, м³/с", head: "Пайдалы арын, м", efficiency: "ПӘК, 0–1", duration: "Ұзақтығы, сағат (міндетті емес)", calculate: "Сценарийді есептеу", calculating: "Есептелуде…", result: "Сценарий нәтижесі", power: "Қуат, МВт", energy: "Энергия, МВт·сағ", noDuration: "Энергияны есептеу үшін ұзақтығын енгізіңіз.", disclaimer: "Гипотетикалық тұрақты режим. Бұл өлшенген өндіріс, болжам немесе себептік әсер бағасы емес. Кіріс деректердің белгісіздігі бағаланбаған.", assumptions: "Есептің жорамалдары мен дереккөздері", noncausal: "Байланыстар деректердің негізін көрсетеді; ортақ өзен турбина шығынын немесе себептік әсерді дәлелдемейді.", error: "Бағалауды жүктеу мүмкін болмады", unselected: "Деректерді көру үшін СЭС таңдаңыз. Сценарий мәндері сіздің нақты жорамалдарыңыз болып қалады.", coverage: "Қамту мәліметтері", relationDetails: "Байланыс негізі", reference: "Дереккөз",
  },
};

type Entity = { entity_id: string; canonical_name: string; entity_type?: string };
type Gap = { code: string; message?: string };
type EvidenceRecord = { evidence_id: string; metric: string; value: unknown; unit?: string; period?: { start?: string; end?: string }; provenance?: unknown; limitations?: string[]; normalized_quantity?: { value?: number | null; unit?: string | null; [key: string]: unknown }; reference_scale_normalization?: unknown };
type Relation = { id: string; subject_id: string; predicate: string; object_id: string; evidence_type?: string; provenance?: unknown; depends_on?: string[] };
type Dossier = { entity?: Entity; related_entities?: Entity[]; relations?: Relation[]; records?: EvidenceRecord[]; sources?: Array<Record<string, unknown>>; coverage?: unknown; gaps?: Gap[]; status?: string };
type Scenario = { status: string; power_mw?: number | null; energy_mwh?: number | null; gaps?: Gap[]; assumptions?: string[]; scientific_references?: Array<{ title: string; url: string }> };
const EMPTY_FORM = { turbine_flow_m3_s: "", net_head_m: "", efficiency: "", duration_hours: "" };
const SCALE_COPY = {
  en: { title: "Generation scale reconciliation", original: "Original value", adjusted: "Reference-scale value", factor: "Factor", note: "Relative scale; generation unit is unspecified. Adjusted values are not MW or MWh. Confirmed power units use MW; confirmed energy units use MWh.", periods: "Period factors and evidence" },
  ru: { title: "Согласование масштаба выработки", original: "Исходное значение", adjusted: "Значение в опорном масштабе", factor: "Коэффициент", note: "Относительный масштаб; единица выработки не указана. Скорректированные значения не являются МВт или МВт·ч. Подтверждённая мощность приводится к МВт, энергия — к МВт·ч.", periods: "Коэффициенты по периодам и основания" },
  kk: { title: "Өндіріс мәндерінің масштабын сәйкестендіру", original: "Бастапқы мән", adjusted: "Тірек масштабындағы мән", factor: "Коэффициент", note: "Салыстырмалы масштаб; өндіріс бірлігі көрсетілмеген. Түзетілген мәндер МВт немесе МВт·сағ емес. Расталған қуат МВт-қа, энергия МВт·сағ-қа келтіріледі.", periods: "Кезең коэффициенттері мен негіздері" },
};
function display(value: unknown, missing = "—"): string {
  if (value == null) return missing;
  if (typeof value === "number") return value.toLocaleString("en-US", { maximumFractionDigits: 6, useGrouping: false });
  return typeof value === "object" ? JSON.stringify(value, null, 2) : String(value);
}
function safeUrl(value: unknown): string | undefined {
  if (typeof value !== "string") return undefined;
  try { const url = new URL(value); return ["http:", "https:"].includes(url.protocol) ? url.href : undefined; } catch { return undefined; }
}

export default function AssessmentPanel() {
  const { i18n } = useTranslation();
  const language = i18n.language.split("-")[0];
  const copy = COPY[language === "ru" || language === "kk" ? language : "en"];
  const scaleCopy = SCALE_COPY[language === "ru" || language === "kk" ? language : "en"];
  const [open, setOpen] = useState(false);
  const [reload, setReload] = useState(0);
  const [entities, setEntities] = useState<Entity[]>([]);
  const [inventoryLoading, setInventoryLoading] = useState(false);
  const [inventoryError, setInventoryError] = useState("");
  const [inventoryStatus, setInventoryStatus] = useState("");
  const [normalization, setNormalization] = useState<{ examples?: Array<Record<string, unknown>>; periods?: unknown[]; limitations?: string[] } | null>(null);
  const [normalizationError, setNormalizationError] = useState("");
  const [selected, setSelected] = useState("");
  const [dossier, setDossier] = useState<Dossier | null>(null);
  const [evidenceLoading, setEvidenceLoading] = useState(false);
  const [evidenceError, setEvidenceError] = useState("");
  const [form, setForm] = useState(EMPTY_FORM);
  const [scenario, setScenario] = useState<Scenario | null>(null);
  const [scenarioLoading, setScenarioLoading] = useState(false);
  const [scenarioError, setScenarioError] = useState("");
  const scenarioRequest = useRef(0);
  const scenarioAbort = useRef<AbortController | null>(null);
  useEffect(() => {
    if (!open) return;
    let current = true;
    const abort = new AbortController();
    setInventoryLoading(true); setInventoryError("");
    setNormalizationError("");
    analyticsApi.assessmentNormalization(abort.signal).then(response => {
      if (current) setNormalization(response.data);
    }).catch(error => { if (current) setNormalizationError(error.message); });
    analyticsApi.assessmentInventory(abort.signal).then(response => {
      if (current) {
        setEntities((response.data?.entities ?? []).filter((entity: Entity) => entity.entity_type === "hydropower_plant"));
        setInventoryStatus(response.data?.status ?? "");
      }
    }).catch(error => { if (current) setInventoryError(error.message); })
      .finally(() => { if (current) setInventoryLoading(false); });
    return () => { current = false; abort.abort(); };
  }, [open, reload]);
  useEffect(() => {
    if (!selected || !open) return;
    let current = true;
    const abort = new AbortController();
    setDossier(null); setEvidenceError(""); setEvidenceLoading(true);
    analyticsApi.assessmentEntity(selected, abort.signal).then(response => {
      if (current) setDossier(response.data);
    }).catch(error => { if (current) setEvidenceError(error.message); })
      .finally(() => { if (current) setEvidenceLoading(false); });
    return () => { current = false; abort.abort(); };
  }, [selected, open, reload]);
  useEffect(() => () => { scenarioRequest.current += 1; scenarioAbort.current?.abort(); }, []);

  function invalidateScenario() {
    scenarioRequest.current += 1; scenarioAbort.current?.abort();
    setScenario(null); setScenarioLoading(false); setScenarioError("");
  }
  async function calculate(event: FormEvent) {
    event.preventDefault();
    invalidateScenario();
    const requestId = scenarioRequest.current;
    const abort = new AbortController(); scenarioAbort.current = abort;
    const inputs: Record<string, unknown> = { flow_basis: "TURBINE_FLOW" };
    Object.entries(form).forEach(([key, value]) => { if (value.trim()) inputs[key] = Number(value); });
    setScenarioLoading(true);
    try {
      const response = await analyticsApi.assessHydropower({ ...(selected ? { entity_id: selected } : {}), inputs }, abort.signal);
      if (requestId === scenarioRequest.current) setScenario(response.data);
    } catch (error) {
      if (requestId === scenarioRequest.current) setScenarioError(error instanceof Error ? error.message : copy.error);
    } finally { if (requestId === scenarioRequest.current) setScenarioLoading(false); }
  }
  const names = new Map([...(dossier?.entity ? [dossier.entity] : []), ...(dossier?.related_entities ?? [])].map(entity => [entity.entity_id, entity.canonical_name]));
  const fields = [["turbine_flow_m3_s", copy.flow], ["net_head_m", copy.head], ["efficiency", copy.efficiency], ["duration_hours", copy.duration]] as const;
  return <details className="assessment-panel" data-testid="assessment-panel" open={open} onToggle={event => {
    const nextOpen = event.currentTarget.open;
    if (!nextOpen) invalidateScenario();
    setOpen(nextOpen);
  }}>
    <summary>{copy.title}</summary>
    {open && <div className="assessment-panel__body">
      <p>{copy.intro}</p>
      <div className="assessment-panel__selection">
        <label>{copy.plant}<select value={selected} disabled={inventoryLoading} onChange={event => {
          setSelected(event.target.value); setDossier(null); setEvidenceError("");
          setForm(EMPTY_FORM); invalidateScenario();
        }}><option value="">{copy.choose}</option>{entities.map(entity => <option key={entity.entity_id} value={entity.entity_id}>{entity.canonical_name}</option>)}</select></label>
        <button type="button" onClick={() => setReload(value => value + 1)} disabled={inventoryLoading}>{copy.retry}</button>
      </div>
      {inventoryLoading && <p role="status">{copy.loading}</p>}
      {inventoryError && <p className="assessment-panel__error" role="alert">{copy.error}: {inventoryError}</p>}
      {!inventoryLoading && !inventoryError && entities.length === 0 && <p>{copy.empty}</p>}
      {inventoryStatus && inventoryStatus !== "ok" && <p>{copy.partial}</p>}
      {evidenceLoading && selected && <p role="status">{copy.loading}</p>}
      {evidenceError && <p className="assessment-panel__error" role="alert">{copy.error}: {evidenceError}</p>}
      {!selected && <p>{copy.unselected}</p>}
      <details className="assessment-panel__normalization"><summary>{scaleCopy.title}</summary>
        <p>{scaleCopy.note}</p>
        {normalizationError && <p role="alert">{copy.error}: {normalizationError}</p>}
        {normalization?.examples?.length ? <DataTable><DataTableHeader><DataTableRow>
          {[copy.plant, copy.period, scaleCopy.original, scaleCopy.adjusted, scaleCopy.factor, copy.sources].map(label => <DataTableHead key={label}>{label}</DataTableHead>)}
        </DataTableRow></DataTableHeader><DataTableBody>{normalization.examples.map((example, index) => <DataTableRow key={index}>
          <DataTableCell>{display(example.canonical_name)}</DataTableCell><DataTableCell>{display(example.year)} / Q{display(example.quarter)}</DataTableCell>
          <DataTableCell>{display(example.generation_value, copy.missing)}</DataTableCell><DataTableCell>{display(example.generation_value_normalized, copy.missing)}</DataTableCell>
          <DataTableCell>{display(example.generation_normalization_factor ?? example.normalization_factor, copy.missing)}</DataTableCell>
          <DataTableCell><details><summary>{copy.details}</summary><pre>{display(example)}</pre></details></DataTableCell>
        </DataTableRow>)}</DataTableBody></DataTable> : <p>{normalizationError ? "" : copy.none}</p>}
        <details><summary>{scaleCopy.periods}</summary><pre>{display(normalization?.periods)}</pre><ul>{normalization?.limitations?.map((limitation, index) => <li key={index}>{limitation}</li>)}</ul></details>
      </details>
      {dossier && <section aria-label={copy.evidence}>
        <h3>{dossier.entity?.canonical_name ?? copy.evidence}</h3>
        <p>{copy.noncausal}</p>
        {dossier.status !== "ok" && <p>{copy.partial}</p>}
        <details open><summary>{copy.gaps} ({dossier.gaps?.length ?? 0})</summary>
          <ul className="assessment-panel__gaps">{(dossier.gaps ?? []).map((gap, index) => <li key={`${gap.code}-${index}`}><code>{gap.code}</code>{gap.message && <span> — {gap.message}</span>}</li>)}</ul>
        </details>
        <details><summary>{copy.records} ({dossier.records?.length ?? 0})</summary>
          {dossier.records?.length ? <DataTable><DataTableHeader><DataTableRow>
            {[copy.metric, scaleCopy.original, copy.unit, "MW / MWh", copy.period, copy.sources].map(label => <DataTableHead key={label}>{label}</DataTableHead>)}
          </DataTableRow></DataTableHeader><DataTableBody>{dossier.records.map((record, index) => <DataTableRow key={`${record.evidence_id}-${index}`}>
            <DataTableCell>{record.metric}</DataTableCell><DataTableCell>{display(record.value, copy.missing)}</DataTableCell><DataTableCell>{record.unit ?? copy.missing}</DataTableCell>
            <DataTableCell>{record.normalized_quantity?.value != null && record.normalized_quantity?.unit ? `${display(record.normalized_quantity.value)} ${record.normalized_quantity.unit}` : copy.missing}</DataTableCell>
            <DataTableCell>{record.period?.start ? `${record.period.start} – ${record.period.end ?? record.period.start}` : copy.missing}</DataTableCell>
            <DataTableCell><details><summary>{copy.details}</summary><pre>{display({ evidence_id: record.evidence_id, provenance: record.provenance, limitations: record.limitations, normalized_quantity: record.normalized_quantity, reference_scale_normalization: record.reference_scale_normalization })}</pre></details></DataTableCell>
          </DataTableRow>)}</DataTableBody></DataTable> : <p>{copy.none}</p>}
        </details>
        <details><summary>{copy.relations} ({dossier.relations?.length ?? 0})</summary>
          {dossier.relations?.length ? <DataTable><DataTableHeader><DataTableRow>{[copy.from, copy.relation, copy.to, copy.basis].map(label => <DataTableHead key={label}>{label}</DataTableHead>)}</DataTableRow></DataTableHeader>
            <DataTableBody>{dossier.relations.map((relation, index) => <DataTableRow key={`${relation.id}-${index}`}>
              <DataTableCell>{names.get(relation.subject_id) ?? relation.subject_id}</DataTableCell><DataTableCell>{relation.predicate}</DataTableCell><DataTableCell>{names.get(relation.object_id) ?? relation.object_id}</DataTableCell>
              <DataTableCell>{relation.evidence_type}<details><summary>{copy.relationDetails}</summary><pre>{display(relation)}</pre></details></DataTableCell>
            </DataTableRow>)}</DataTableBody></DataTable> : <p>{copy.none}</p>}
        </details>
        <details><summary>{copy.sources} ({dossier.sources?.length ?? 0})</summary>
          {dossier.sources?.length ? <ul>{dossier.sources.map((source, index) => <li key={index}>{safeUrl(source.source_url) ? <a href={safeUrl(source.source_url)} target="_blank" rel="noreferrer">{display(source.original_filename ?? source.source_id ?? copy.reference)}</a> : display(source.original_filename ?? source.source_id ?? source.asset_id)}<pre>{display(source)}</pre></li>)}</ul> : <p>{copy.none}</p>}
        </details>
        <details><summary>{copy.coverage}</summary><pre>{display(dossier.coverage)}</pre></details>
      </section>}
      <section className="assessment-panel__scenario" aria-label={copy.scenario}>
        <h3>{copy.scenario}</h3><p>{copy.scenarioNote}</p>
        <form onSubmit={calculate}>
          <div className="assessment-panel__fields">{fields.map(([key, label]) => <label key={key}>{label}<input type="number" step="any" min={key === "efficiency" ? "0.000000001" : "0"} max={key === "efficiency" ? "1" : undefined} required={key !== "duration_hours"} value={form[key]} onChange={event => { setForm(previous => ({ ...previous, [key]: event.target.value })); invalidateScenario(); }} /></label>)}</div>
          <p className="assessment-panel__note">{copy.disclaimer}</p>
          <button type="submit" disabled={scenarioLoading}>{scenarioLoading ? copy.calculating : copy.calculate}</button>
        </form>
        {scenarioError && <p className="assessment-panel__error" role="alert">{scenarioError}</p>}
        {scenario && <div className="assessment-panel__result" role="status" data-testid="hydropower-scenario-result">
          <h4>{copy.result} <code>{scenario.status}</code></h4>
          <dl><div><dt>{copy.power}</dt><dd>{display(scenario.power_mw, copy.missing)}</dd></div><div><dt>{copy.energy}</dt><dd>{display(scenario.energy_mwh, copy.missing)}</dd></div></dl>
          {scenario.energy_mwh == null && <p>{copy.noDuration}</p>}
          {(scenario.gaps ?? []).map((gap, index) => <p key={index}>{gap.code}: {gap.message}</p>)}
          <details><summary>{copy.assumptions}</summary><ul>{scenario.assumptions?.map((assumption, index) => <li key={index}>{assumption}</li>)}</ul><ul>{scenario.scientific_references?.map(reference => <li key={reference.url}>{safeUrl(reference.url) ? <a href={safeUrl(reference.url)} target="_blank" rel="noreferrer">{reference.title}</a> : reference.title}</li>)}</ul></details>
        </div>}
      </section>
      <ImpactScenarioForm key={selected} entityId={selected} />
    </div>}
  </details>;
}
