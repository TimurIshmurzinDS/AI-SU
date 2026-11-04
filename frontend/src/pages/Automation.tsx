import {
  useEffect,
  useState,
} from "react";
import type {
  CSSProperties,
} from "react";
import {
  useTranslation,
} from "react-i18next";

import {
  agentHubApi,
  type AutomationRun,
  type AutomationSchedule,
} from "../api/agentHub";
import { satelliteApi } from "../api/satellite";
import "./Automation.css";


const AUTOMATION_I18N = {
  ru: {
    title: "Автоматизация",
    description:
      "По умолчанию parser запускается раз в неделю. После успешного production-run автоматически формируется Data Digest отчет.",
    saved: "Расписание сохранено.",
    loading: "Загрузка…",
    enabled: "Автоматическое обновление включено",
    frequency: "Частота",
    time: "Время",
    intervalDays: "Интервал, дней",
    weekday: "День недели",
    timezone: "Часовой пояс",
    parserMode: "Режим parser-а",
    daily: "Каждый день",
    everyNDays: "Каждые N дней",
    weekly: "Раз в неделю",
    biweekly: "Раз в 2 недели",
    monthly: "Раз в месяц",
    monday: "Понедельник",
    tuesday: "Вторник",
    wednesday: "Среда",
    thursday: "Четверг",
    friday: "Пятница",
    saturday: "Суббота",
    sunday: "Воскресенье",
    changedOnly: "Только изменения (рекомендуется)",
    full: "Полный production-run",
    save: "Сохранить",
    runNow: "Запустить сейчас",
    status: "Состояние",
    nextRun: "Следующий запуск",
    lastStart: "Последний старт",
    lastSuccess: "Последний успешный",
    lastError: "Последняя ошибка",
    recentRuns: "Последние запуски",
    start: "Старт",
    trigger: "Триггер",
    runStatus: "Статус",
    returnCode: "Код возврата",
    report: "Отчет",
    satelliteRuns: "Обработка спутниковых данных",
    retrySatellite: "Повторить публикацию",
    source: "Источник",
    stage: "Этап / прогресс",
  },
  kk: {
    title: "Автоматтандыру",
    description:
      "Әдепкіде parser аптасына бір рет іске қосылады. Сәтті production-run аяқталғаннан кейін Data Digest есебі автоматты түрде жасалады.",
    saved: "Кесте сақталды.",
    loading: "Жүктелуде…",
    enabled: "Автоматты жаңарту қосулы",
    frequency: "Жиілік",
    time: "Уақыт",
    intervalDays: "Аралық, күн",
    weekday: "Апта күні",
    timezone: "Уақыт белдеуі",
    parserMode: "Parser режимі",
    daily: "Күн сайын",
    everyNDays: "Әр N күн сайын",
    weekly: "Аптасына бір рет",
    biweekly: "2 апта сайын",
    monthly: "Айына бір рет",
    monday: "Дүйсенбі",
    tuesday: "Сейсенбі",
    wednesday: "Сәрсенбі",
    thursday: "Бейсенбі",
    friday: "Жұма",
    saturday: "Сенбі",
    sunday: "Жексенбі",
    changedOnly: "Тек өзгерістер (ұсынылады)",
    full: "Толық production-run",
    save: "Сақтау",
    runNow: "Қазір іске қосу",
    status: "Күйі",
    nextRun: "Келесі іске қосу",
    lastStart: "Соңғы іске қосу",
    lastSuccess: "Соңғы сәтті",
    lastError: "Соңғы қате",
    recentRuns: "Соңғы іске қосулар",
    start: "Басталуы",
    trigger: "Триггер",
    runStatus: "Күй",
    returnCode: "Қайтару коды",
    report: "Есеп",
    satelliteRuns: "Спутниктік деректерді өңдеу",
    retrySatellite: "Жариялауды қайталау",
    source: "Дереккөз",
    stage: "Кезең / орындалу",
  },
  en: {
    title: "Automation",
    description:
      "By default, the parser runs once a week. After a successful production run, a Data Digest report is created automatically.",
    saved: "Schedule saved.",
    loading: "Loading…",
    enabled: "Automatic refresh enabled",
    frequency: "Frequency",
    time: "Time",
    intervalDays: "Interval, days",
    weekday: "Weekday",
    timezone: "Timezone",
    parserMode: "Parser mode",
    daily: "Every day",
    everyNDays: "Every N days",
    weekly: "Once a week",
    biweekly: "Every 2 weeks",
    monthly: "Once a month",
    monday: "Monday",
    tuesday: "Tuesday",
    wednesday: "Wednesday",
    thursday: "Thursday",
    friday: "Friday",
    saturday: "Saturday",
    sunday: "Sunday",
    changedOnly: "Changes only (recommended)",
    full: "Full production run",
    save: "Save",
    runNow: "Run now",
    status: "Status",
    nextRun: "Next run",
    lastStart: "Last start",
    lastSuccess: "Last successful",
    lastError: "Last error",
    recentRuns: "Recent runs",
    start: "Start",
    trigger: "Trigger",
    runStatus: "Status",
    returnCode: "Return code",
    report: "Report",
    satelliteRuns: "Satellite processing",
    retrySatellite: "Retry publication",
    source: "Source",
    stage: "Stage / progress",
  },
} as const;


const box:
  CSSProperties = {
    border:
      "1px solid var(--app-border, rgba(127,127,127,.22))",
    borderRadius: 5,
    padding: 18,
    background:
      "var(--app-surface, var(--card, rgba(127,127,127,.04)))",
    color:
      "var(--app-text, inherit)",
  };

const inputStyle:
  CSSProperties = {
    width: "100%",
    borderRadius: 3,
    border:
      "1px solid var(--app-border, rgba(127,127,127,.28))",
    background:
      "var(--app-input, transparent)",
    color:
      "var(--app-text, inherit)",
    padding: "9px 10px",
    boxSizing: "border-box",
  };


export default function Automation() {
  const {
    t,
    i18n,
  } = useTranslation();

  Object.entries(
    AUTOMATION_I18N,
  ).forEach(
    ([
      language,
      bundle,
    ]) => {
      i18n.addResourceBundle(
        language,
        "translation",
        {
          automationPage:
            bundle,
        },
        true,
        true,
      );
    },
  );

  const tr =
    (
      key: string,
    ) =>
      t(
        `automationPage.${key}`,
      );

  const locale =
    (
      i18n.resolvedLanguage
      || i18n.language
    ).startsWith("kk")
      ? "kk-KZ"
      : (
        i18n.resolvedLanguage
        || i18n.language
      ).startsWith("en")
        ? "en-US"
        : "ru-RU";

  const [
    schedule,
    setSchedule,
  ] =
    useState<
      AutomationSchedule | null
    >(null);

  const [
    runs,
    setRuns,
  ] =
    useState<
      AutomationRun[]
    >([]);
  const [satelliteJobs, setSatelliteJobs] = useState<any[]>([]);

  const [
    message,
    setMessage,
  ] =
    useState("");

  const [
    error,
    setError,
  ] =
    useState("");

  const [
    busy,
    setBusy,
  ] =
    useState(false);


  function formatDate(
    value:
      | string
      | null,
  ) {
    return value
      ? new Date(
          value,
        ).toLocaleString(
          locale,
        )
      : "—";
  }


  async function load() {
    try {
      setError("");

      const [
        nextSchedule,
        nextRuns,
        nextJobs,
      ] =
        await Promise.all([
          agentHubApi.schedule(),
          agentHubApi.runs(),
          satelliteApi.jobs(),
        ]);

      setSchedule(
        nextSchedule,
      );
      setRuns(
        nextRuns,
      );
      setSatelliteJobs(nextJobs.filter((job) => job.source_type === "satellite"));

    } catch (cause) {
      setError(
        cause instanceof Error
          ? cause.message
          : String(cause),
      );
    }
  }

  async function retrySatellite(jobId: string) {
    try {
      setError("");
      const pending = await satelliteApi.retry(jobId);
      setSatelliteJobs((items) => items.map((item) => item.id === jobId ? pending : item));
      for (let attempt = 0; attempt < 50; attempt += 1) {
        const current = await satelliteApi.job(jobId);
        setSatelliteJobs((items) => items.map((item) => item.id === jobId ? current : item));
        if (["ready", "failed"].includes(current.status)) return;
        await new Promise((resolve) => window.setTimeout(resolve, 1200));
      }
      throw new Error("SATELLITE_JOB_POLL_TIMEOUT");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : String(cause));
    }
  }


  useEffect(() => {
    void load();
  }, []);


  function patch<
    K extends keyof AutomationSchedule
  >(
    key: K,
    value:
      AutomationSchedule[K],
  ) {
    if (!schedule) {
      return;
    }

    setSchedule({
      ...schedule,
      [key]: value,
    });
  }


  async function save() {
    if (!schedule) {
      return;
    }

    setBusy(true);
    setError("");
    setMessage("");

    try {
      const saved =
        await agentHubApi
          .updateSchedule({
            enabled:
              schedule.enabled,
            frequency:
              schedule.frequency,
            interval_value:
              schedule.interval_value,
            weekday:
              schedule.weekday,
            run_time:
              String(
                schedule.run_time,
              ).slice(0, 5),
            timezone:
              schedule.timezone,
            parser_mode:
              schedule.parser_mode,
          });

      setSchedule(
        saved,
      );
      setMessage(
        tr(
          "saved",
        ),
      );

    } catch (cause) {
      setError(
        cause instanceof Error
          ? cause.message
          : String(cause),
      );

    } finally {
      setBusy(false);
    }
  }


  async function runNow() {
    setBusy(true);
    setError("");
    setMessage("");

    try {
      const result =
        await agentHubApi
          .runNow();

      setMessage(
        result.message,
      );

      window.setTimeout(
        () =>
          void load(),
        1500,
      );

    } catch (cause) {
      setError(
        cause instanceof Error
          ? cause.message
          : String(cause),
      );

    } finally {
      setBusy(false);
    }
  }


  if (!schedule) {
    return (
      <div
        style={{
          padding: 24,
          color:
            "var(--app-text, inherit)",
        }}
      >
        {error
          || tr(
            "loading",
          )}
      </div>
    );
  }


  const weekdays = [
    "monday",
    "tuesday",
    "wednesday",
    "thursday",
    "friday",
    "saturday",
    "sunday",
  ];


  return (
    <div
      className="automation-page-v2"
      style={{
        color:
          "var(--app-text, inherit)",
      }}
    >
      <h1
        className="automation-title-v2"
        style={{
          marginBottom: 4,
        }}
      >
        {tr(
          "title",
        )}
      </h1>

      <p
        className="automation-description-v2"
        style={{
          opacity: 0.65,
          marginTop: 0,
        }}
      >
        {tr(
          "description",
        )}
      </p>

      {error && (
        <div
          style={{
            ...box,
            borderColor:
              "#c55",
            marginBottom: 14,
          }}
        >
          {error}
        </div>
      )}

      {message && (
        <div
          style={{
            ...box,
            marginBottom: 14,
          }}
        >
          {message}
        </div>
      )}

      <div
        className="automation-grid-v2"
        style={{
          display: "grid",
          gridTemplateColumns:
            "minmax(0, 1fr) minmax(280px, .8fr)",
          gap: 16,
        }}
      >
        <section
          style={box}
        >
          <label
            style={{
              display: "flex",
              alignItems: "center",
              gap: 9,
              marginBottom: 18,
            }}
          >
            <input
              type="checkbox"
              checked={
                schedule.enabled
              }
              onChange={
                (event) =>
                  patch(
                    "enabled",
                    event
                      .target
                      .checked,
                  )
              }
            />
            <strong>
              {tr(
                "enabled",
              )}
            </strong>
          </label>

          <div
            style={{
              display: "grid",
              gridTemplateColumns:
                "repeat(2, minmax(0, 1fr))",
              gap: 12,
            }}
          >
            <label>
              <div
                style={{
                  marginBottom: 5,
                  opacity: 0.7,
                }}
              >
                {tr(
                  "frequency",
                )}
              </div>

              <select
                style={
                  inputStyle
                }
                value={
                  schedule.frequency
                }
                onChange={
                  (event) =>
                    patch(
                      "frequency",
                      (event.target.value as AutomationSchedule["frequency"]),
                    )
                }
              >
                <option value="daily">
                  {tr(
                    "daily",
                  )}
                </option>
                <option value="every_n_days">
                  {tr(
                    "everyNDays",
                  )}
                </option>
                <option value="weekly">
                  {tr(
                    "weekly",
                  )}
                </option>
                <option value="biweekly">
                  {tr(
                    "biweekly",
                  )}
                </option>
                <option value="monthly">
                  {tr(
                    "monthly",
                  )}
                </option>
              </select>
            </label>

            <label>
              <div
                style={{
                  marginBottom: 5,
                  opacity: 0.7,
                }}
              >
                {tr(
                  "time",
                )}
              </div>
              <input
                style={
                  inputStyle
                }
                type="time"
                value={
                  String(
                    schedule.run_time,
                  ).slice(0, 5)
                }
                onChange={
                  (event) =>
                    patch(
                      "run_time",
                      event
                        .target
                        .value,
                    )
                }
              />
            </label>

            {schedule.frequency
              === "every_n_days"
              && (
              <label>
                <div
                  style={{
                    marginBottom: 5,
                    opacity: 0.7,
                  }}
                >
                  {tr(
                    "intervalDays",
                  )}
                </div>
                <input
                  style={
                    inputStyle
                  }
                  type="number"
                  min={1}
                  max={365}
                  value={
                    schedule
                      .interval_value
                  }
                  onChange={
                    (event) =>
                      patch(
                        "interval_value",
                        Number(
                          event
                            .target
                            .value,
                        ),
                      )
                  }
                />
              </label>
            )}

            {schedule.frequency
              === "weekly"
              && (
              <label>
                <div
                  style={{
                    marginBottom: 5,
                    opacity: 0.7,
                  }}
                >
                  {tr(
                    "weekday",
                  )}
                </div>
                <select
                  style={
                    inputStyle
                  }
                  value={
                    schedule.weekday
                  }
                  onChange={
                    (event) =>
                      patch(
                        "weekday",
                        Number(
                          event
                            .target
                            .value,
                        ),
                      )
                  }
                >
                  {weekdays.map(
                    (
                      key,
                      index,
                    ) => (
                      <option
                        value={
                          index
                        }
                        key={
                          key
                        }
                      >
                        {tr(
                          key,
                        )}
                      </option>
                    ),
                  )}
                </select>
              </label>
            )}

            <label>
              <div
                style={{
                  marginBottom: 5,
                  opacity: 0.7,
                }}
              >
                {tr(
                  "timezone",
                )}
              </div>
              <input
                style={
                  inputStyle
                }
                value={
                  schedule.timezone
                }
                onChange={
                  (event) =>
                    patch(
                      "timezone",
                      event
                        .target
                        .value,
                    )
                }
              />
            </label>

            <label>
              <div
                style={{
                  marginBottom: 5,
                  opacity: 0.7,
                }}
              >
                {tr(
                  "parserMode",
                )}
              </div>
              <select
                style={
                  inputStyle
                }
                value={
                  schedule
                    .parser_mode
                }
                onChange={
                  (event) =>
                    patch(
                      "parser_mode",
                      (event.target.value as AutomationSchedule["parser_mode"]),
                    )
                }
              >
                <option value="changed_only">
                  {tr(
                    "changedOnly",
                  )}
                </option>
                <option value="full">
                  {tr(
                    "full",
                  )}
                </option>
              </select>
            </label>
          </div>

          <div
            style={{
              display: "flex",
              gap: 8,
              marginTop: 18,
            }}
          >
            <button
              disabled={busy}
              onClick={() =>
                void save()
              }
              style={{
                ...inputStyle,
                width: "auto",
                cursor: "pointer",
              }}
            >
              {tr(
                "save",
              )}
            </button>

            <button
              disabled={busy}
              onClick={() =>
                void runNow()
              }
              style={{
                ...inputStyle,
                width: "auto",
                cursor: "pointer",
              }}
            >
              {tr(
                "runNow",
              )}
            </button>
          </div>
        </section>

        <section
          style={box}
        >
          <h3
            style={{
              marginTop: 0,
            }}
          >
            {tr(
              "status",
            )}
          </h3>

          <div
            style={{
              display: "grid",
              gap: 10,
            }}
          >
            {[
              [
                "nextRun",
                schedule
                  .next_run_at,
              ],
              [
                "lastStart",
                schedule
                  .last_started_at,
              ],
              [
                "lastSuccess",
                schedule
                  .last_success_at,
              ],
              [
                "lastError",
                schedule
                  .last_failed_at,
              ],
            ].map(
              ([
                key,
                value,
              ]) => (
                <div
                  key={
                    key
                  }
                >
                  <small
                    style={{
                      opacity: 0.55,
                    }}
                  >
                    {tr(String(key))}
                  </small>
                  <div>
                    {formatDate(
                      value,
                    )}
                  </div>
                </div>
              ),
            )}
          </div>
        </section>
      </div>

      <section
        className="automation-runs-v2"
        style={{
          ...box,
          marginTop: 16,
        }}
      >
        <h3
          style={{
            marginTop: 0,
          }}
        >
          {tr(
            "recentRuns",
          )}
        </h3>

        <div
          className="automation-runs-scroll-v2"
          style={{
            overflowX: "auto",
          }}
        >
          <table
            className="automation-runs-table-v2"
            style={{
              width: "100%",
              borderCollapse:
                "collapse",
              fontSize: 13,
            }}
          >
            <thead>
              <tr>
                <th align="left">
                  {tr(
                    "start",
                  )}
                </th>
                <th align="left">
                  {tr(
                    "trigger",
                  )}
                </th>
                <th align="left">
                  {tr(
                    "runStatus",
                  )}
                </th>
                <th align="left">
                  {tr(
                    "returnCode",
                  )}
                </th>
                <th align="left">
                  {tr(
                    "report",
                  )}
                </th>
              </tr>
            </thead>

            <tbody>
              {runs.map(
                (run) => (
                  <tr
                    key={
                      run.id
                    }
                  >
                    <td
                      style={{
                        padding:
                          "8px 0",
                      }}
                    >
                      {formatDate(
                        run.started_at,
                      )}
                    </td>
                    <td>
                      {
                        run.trigger_type
                      }
                    </td>
                    <td>
                      {
                        run.status
                      }
                    </td>
                    <td>
                      {
                        run.returncode
                        ?? "—"
                      }
                    </td>
                    <td>
                      {
                        run.report_id
                        ?? "—"
                      }
                    </td>
                  </tr>
                ),
              )}
            </tbody>
          </table>
        </div>
      </section>

      <section className="automation-runs-v2" style={{ ...box, marginTop: 16 }}>
        <h3 style={{ marginTop: 0 }}>{tr("satelliteRuns")}</h3>
        <div className="automation-runs-scroll-v2" style={{ overflowX: "auto" }}>
          <table className="automation-runs-table-v2" style={{ width: "100%", borderCollapse: "collapse", fontSize: 13 }}>
            <colgroup><col style={{ width: "16%" }} /><col style={{ width: "30%" }} /><col style={{ width: "12%" }} /><col style={{ width: "27%" }} /><col style={{ width: "15%" }} /></colgroup>
            <thead><tr><th align="left">{tr("start")}</th><th align="left">{tr("source")}</th><th align="left">{tr("runStatus")}</th><th align="left">{tr("stage")}</th><th /></tr></thead>
            <tbody>{satelliteJobs.map((job) => <tr key={job.id}>
              <td style={{ padding: "8px 0" }}>{formatDate(job.created_at)}</td>
              <td><div>{job.source_id ?? "—"}</div><small><code>{job.id}</code></small></td>
              <td>{job.status}</td>
              <td>{job.metadata?.stage ?? "—"} · {job.metadata?.progress_percent ?? 0}%
                {job.result && <small style={{ display: "block" }}>cache {job.result.cache ?? "—"} · graph {job.result.graph?.state ?? "—"} · run {job.result.run?.processing_run_id ?? "—"}</small>}
              </td>
              <td>{["ready", "failed"].includes(job.status) && <button type="button" onClick={() => void retrySatellite(job.id)}>{tr("retrySatellite")}</button>}</td>
            </tr>)}</tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
