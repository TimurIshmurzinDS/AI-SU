import { useCallback, useEffect, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { agentHubApi, type AgentReport, type AgentThread } from "../api/agentHub";
import { ensureWorkspaceTranslations, formatDate, reportQuestion, ReportDrawer } from "./AgentWorkspace";
import "./Reports.css";

type Filter = "all" | AgentReport["report_type"];

const COPY = {
  ru: { description: "Сохранённые результаты анализа и их источники.", loading: "Загрузка отчётов…", missing: "Отчёт не найден или удалён.", error: "Не удалось загрузить отчёты.", deleteError: "Не удалось удалить отчёт.", filters: "Тип отчёта" },
  kk: { description: "Сақталған талдау нәтижелері мен олардың дереккөздері.", loading: "Есептер жүктелуде…", missing: "Есеп табылмады немесе жойылған.", error: "Есептерді жүктеу мүмкін болмады.", deleteError: "Есепті жою мүмкін болмады.", filters: "Есеп түрі" },
  en: { description: "Saved analysis results and their sources.", loading: "Loading reports…", missing: "This report was not found or has been deleted.", error: "Could not load reports.", deleteError: "Could not delete the report.", filters: "Report type" },
} as const;

const EMPTY_COPY = {
  ru: { library: "Сохранённых отчётов пока нет.", libraryHint: "Когда появятся отчёты, их можно будет открыть здесь вместе с источниками.", filtered: "По этому запросу отчёты не найдены.", reset: "Сбросить поиск и фильтры", agents: "Открыть агентов" },
  kk: { library: "Әзірге сақталған есептер жоқ.", libraryHint: "Есептер пайда болғанда, оларды осы жерден дереккөздерімен бірге ашуға болады.", filtered: "Бұл сұрау бойынша есептер табылмады.", reset: "Іздеу мен сүзгілерді тазалау", agents: "Агенттерді ашу" },
  en: { library: "No saved reports yet.", libraryHint: "When reports become available, you can open them here with their sources.", filtered: "No reports match this search or filter.", reset: "Clear search and filters", agents: "Open agents" },
} as const;

export default function Reports() {
  const { t, i18n } = useTranslation();
  ensureWorkspaceTranslations(i18n);
  const language = (i18n.resolvedLanguage || i18n.language || "ru").slice(0, 2);
  const copy = COPY[language === "kk" ? "kk" : language === "en" ? "en" : "ru"];
  const emptyCopy = EMPTY_COPY[language === "kk" ? "kk" : language === "en" ? "en" : "ru"];
  const tr = (key: string) => t(`agentWorkspace.${key}`);
  const [params, setParams] = useSearchParams();
  const navigate = useNavigate();
  const [reports, setReports] = useState<AgentReport[]>([]);
  const [threads, setThreads] = useState<AgentThread[]>([]);
  const [filter, setFilter] = useState<Filter>("all");
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [operationError, setOperationError] = useState("");
  const [lookup, setLookup] = useState<{ id: number; pending: boolean; report: AgentReport | null } | null>(null);

  const load = useCallback(async () => {
    setLoading(true); setError("");
    const [reportResult, threadResult] = await Promise.allSettled([agentHubApi.reports(), agentHubApi.threads()]);
    if (reportResult.status === "fulfilled") setReports(reportResult.value);
    else setError(reportResult.reason instanceof Error ? reportResult.reason.message : String(reportResult.reason));
    if (threadResult.status === "fulfilled") setThreads(threadResult.value);
    setLoading(false);
  }, []);
  useEffect(() => { void load(); }, [load]);

  const visible = useMemo(() => {
    const query = search.trim().toLocaleLowerCase();
    return reports.filter((report) => {
      if (filter !== "all" && report.report_type !== filter) return false;
      const text = [report.title, report.summary || "", reportQuestion(report, tr("digestRequest")) || "", report.report_type, report.agent_name, report.provider, report.model || ""].join(" ").toLocaleLowerCase();
      return !query || text.includes(query);
    });
  }, [reports, search, filter, language]);
  const selectedId = Number(params.get("report"));
  const listedReport = selectedId > 0 ? reports.find((report) => report.id === selectedId) : undefined;
  useEffect(() => {
    if (loading || error || selectedId <= 0 || !Number.isInteger(selectedId) || listedReport) return;
    let active = true;
    setLookup({ id: selectedId, pending: true, report: null });
    agentHubApi.report(selectedId).then(
      (report) => { if (active) setLookup({ id: selectedId, pending: false, report }); },
      () => { if (active) setLookup({ id: selectedId, pending: false, report: null }); },
    );
    return () => { active = false; };
  }, [loading, error, selectedId, listedReport]);
  const selected = listedReport ?? (lookup?.id === selectedId ? lookup.report ?? undefined : undefined);
  const lookupPending = selectedId > 0 && Number.isInteger(selectedId) && !listedReport &&
    (lookup?.id !== selectedId || lookup.pending);
  function selectReport(id: number | null) {
    setParams((current) => { const next = new URLSearchParams(current); if (id == null) next.delete("report"); else next.set("report", String(id)); return next; });
  }
  async function removeReport(report: AgentReport) {
    if (!window.confirm(tr("confirmDeleteReport"))) return;
    setOperationError("");
    try { await agentHubApi.deleteReport(report.id); selectReport(null); await load(); }
    catch (cause) { const message = cause instanceof Error ? cause.message : String(cause); setOperationError(message); window.alert(message); }
  }
  const filters: [Filter, string][] = [["all", tr("filterAll")], ["decision", tr("filterDecision")], ["data_digest", tr("filterData")], ["ingestion", tr("ingestion")]];
  const typeLabel = (report: AgentReport) => report.report_type === "decision" ? tr("decisionShort") : report.report_type === "data_digest" ? tr("digestShort") : tr("ingestion");
  return (
    <div className="reports-page">
      <header className="reports-header"><div><h1>{tr("reports")}</h1><p>{copy.description}</p></div><button type="button" className="reports-refresh" onClick={() => void load()} disabled={loading}>{tr("refresh")}</button></header>
      <div className="reports-controls">
        <label><span>{tr("searchReports")}</span><input type="search" aria-label={tr("searchReports").replace(/[….]+$/, "")} value={search} onChange={(event) => setSearch(event.target.value)} /></label>
        <div className="reports-filters" role="group" aria-label={copy.filters}>{filters.map(([key, label]) => <button type="button" key={key} aria-pressed={filter === key} onClick={() => setFilter(key)}>{label}</button>)}</div>
        {!loading && !error && <div className="reports-count" role="status">{t("agentWorkspace.reportsCount", { count: visible.length })}</div>}
      </div>
      {error && <div className="reports-error" role="alert">{copy.error} {error}</div>}
      {operationError && <div className="reports-error" role="alert">{copy.deleteError} {operationError}</div>}
      {!loading && !error && !lookupPending && params.has("report") && !selected && <div className="reports-error" role="alert">{copy.missing}</div>}
      {loading ? <div className="reports-state" role="status">{copy.loading}</div> : !error && visible.length === 0 ? <div className="reports-empty">
          <strong>{reports.length === 0 ? emptyCopy.library : emptyCopy.filtered}</strong>
          {reports.length === 0 ? <><p>{emptyCopy.libraryHint}</p><Link to="/agents">{emptyCopy.agents}</Link></> :
            <button type="button" onClick={() => { setSearch(""); setFilter("all"); }}>{emptyCopy.reset}</button>}
        </div> :
        <div className="reports-list">{visible.map((report) => <button type="button" className="reports-item" key={report.id} onClick={() => selectReport(report.id)}>
          <span className="reports-item-meta"><span>{typeLabel(report)}</span><time dateTime={report.generated_at}>{formatDate(report.generated_at, language, true)}</time></span>
          <h2>{report.title}</h2><p>{report.summary || tr("noSummary")}</p><span className="reports-item-footer">{tr("open")}</span>
        </button>)}</div>}
      {selected && <ReportDrawer report={selected} threads={threads} onClose={() => selectReport(null)} onDelete={(report) => void removeReport(report)} onGoToThread={(id) => navigate(`/agents?thread=${id}`)} />}
    </div>
  );
}
