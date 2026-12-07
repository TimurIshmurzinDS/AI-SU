import {
  Fragment,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import type {
  ReactNode,
} from "react";
import { createPortal } from "react-dom";
import { useNavigate } from "react-router-dom";
import {
  useTranslation,
} from "react-i18next";

import {
  agentHubApi,
  type AgentReport,
  type AgentStatus,
  type AgentThread,
} from "../api/agentHub";
import { analyticsApi } from "../api/analytics";
import { mapApi } from "../api/map";

import "./AgentWorkspace.css";
import { SurfaceAreaAttachments } from "../features/surfaceArea/SurfaceAreaAttachment";
import { RiverStatisticsAttachment } from "../features/riverStatistics/RiverStatisticsAttachment";
import { AgentGeoJsonAttachment } from "../features/map/AgentGeoJsonAttachment";
import {
  suggestedWaterQuestion,
  takeWaterAgentContext,
  type WaterAgentContext,
} from "../features/map/agentContext";
import {
  getAgentPromptExamples,
  getAgentPromptExamplesLabel,
} from "../features/agent/promptExamples";
import {
  formatDateTime,
  formatReportsCount,
  normalizeUiLang,
} from "../utils/formatters";


type AgentMode =
  | "decision"
  | "data_digest";

type DecisionModel =
  | "claude"
  | "ai_su_local";

type ReportFilter =
  | "all"
  | "decision"
  | "data_digest"
  | "ingestion";

interface PendingMessage {
  type: AgentMode;
  question: string;
}


const AGENT_WORKSPACE_I18N = {
  ru: {
    eyebrowAgents: "AI Agents",
    chats: "Чаты",
    newChat: "+ Новый",
    reportsCount: "{{count}} отчётов",
    deleteChatTitle: "Удалить чат, сохранив отчёты",
    chatDeleteHint: "Удаление чата не удаляет сохранённые отчёты.",
    currentChat: "Текущий чат",
    newChatTitle: "Новый чат",
    decisionAgent: "Decision Agent",
    dataDigest: "Data Digest",
    close: "Закрыть",
    copyMarkdown: "Копировать Markdown",
    openChat: "Открыть чат",
    deleteReport: "Удалить отчёт",
    request: "Запрос",
    technicalSources: "Технические источники",
    startAnalysis: "Задайте вопрос по данным бассейна",
    startAnalysisDescription:
      "Анализ гидропостов, ГЭС, спутниковых данных и прогнозов погоды с указанием источников.",
    openSeparately: "Открыть отдельно",
    collapse: "Свернуть",
    expand: "Развернуть",
    reportReady: "Отчёт сформирован.",
    digestRequest: "Сформировать сводку по данным",
    decisionThinking:
      "Собираю evidence из DWH и GraphDB и формирую отчёт…",
    digestThinking:
      "Считаю состояние данных и формирую сводку…",
    decisionPlaceholder:
      "Спросите Decision Agent о данных, динамике, рисках, объектах или связях…",
    sendHint: "Enter — отправить, Shift+Enter — новая строка",
    send: "Отправить",
    analyzing: "Анализ…",
    digestDescription:
      "Backend сначала считает DWH/GraphDB статистику; модель только оформляет текстовую выжимку.",
    createDigest: "Создать сводку",
    digestCreating: "Формирование…",
    independentHistory: "История отчётов",
    reports: "Отчёты",
    openLibrary: "Открыть в отчётах",
    ingestion: "Загрузка данных",
    refresh: "Обновить",
    searchReports: "Поиск отчётов…",
    filterAll: "Все",
    filterDecision: "Решения",
    filterData: "Данные",
    decisionShort: "Решение",
    digestShort: "Данные",
    modelLabel: "Модель",
    examplesToggle: "Примеры",
    hideErrors: "Скрыть ошибки",
    errorBadge: "Ошибка",
    open: "Открыть",
    delete: "Удалить",
    noSummary: "Без краткой сводки",
    nothingFound: "Ничего не найдено.",
    confirmDeleteChat:
      "Удалить этот чат? Отчёты из него останутся в библиотеке отчётов.",
    confirmDeleteReport:
      "Удалить этот отчёт? Он исчезнет и из чата, и из библиотеки отчётов.",
    dataSummaryChat: "Сводка данных",
    copyFailed: "Не удалось скопировать отчёт.",
    renameChat: "Переименовать чат",
    renameChatPrompt: "Новое название чата",
    evidenceAnalysis: "Как получен ответ",
    storesUsed: "Источники",
    sufficiency: "Достаточность",
    retrievalTrace: "Маршрут получения данных",
    evidenceItems: "элементов evidence",
    evidence: "Доказательства",
    conflict: "Конфликт",
    scientificTrace: "Утверждения, доказательства, вычисления и источники",
    supportNotice: "PARTIALLY_SUPPORTED подтверждает корректность ссылок на доказательства, но не проверяет смысл утверждения автоматически.",
    computation: "Вычисление",
    source: "источник",
    notSpecified: "не указан",
    records: "записей",
  },
  kk: {
    eyebrowAgents: "AI Agents",
    chats: "Чаттар",
    newChat: "+ Жаңа",
    reportsCount: "{{count}} есеп",
    deleteChatTitle: "Есептерді сақтап, чатты жою",
    chatDeleteHint: "Чатты жою сақталған есептерді жоймайды.",
    currentChat: "Ағымдағы чат",
    newChatTitle: "Жаңа чат",
    decisionAgent: "Decision Agent",
    dataDigest: "Data Digest",
    close: "Жабу",
    copyMarkdown: "Markdown көшіру",
    openChat: "Чатты ашу",
    deleteReport: "Есепті жою",
    request: "Сұрау",
    technicalSources: "Техникалық дереккөздер",
    startAnalysis: "Бассейн деректері бойынша сұрақ қойыңыз",
    startAnalysisDescription:
      "Гидробекеттерді, СЭС-терді, спутниктік деректер мен ауа райы болжамдарын дереккөздерімен талдау.",
    openSeparately: "Бөлек ашу",
    collapse: "Жию",
    expand: "Ашу",
    reportReady: "Есеп дайын.",
    digestRequest: "Деректер бойынша қорытынды жасау",
    decisionThinking:
      "DWH және GraphDB-ден evidence жинап, есеп дайындап жатырмын…",
    digestThinking:
      "Деректер күйін есептеп, қорытынды дайындап жатырмын…",
    decisionPlaceholder:
      "Decision Agent-тен деректер, динамика, тәуекелдер, нысандар немесе байланыстар туралы сұраңыз…",
    sendHint: "Enter — жіберу, Shift+Enter — жаңа жол",
    send: "Жіберу",
    analyzing: "Талдау…",
    digestDescription:
      "Backend алдымен DWH/GraphDB статистикасын есептейді; жергілікті модель тек мәтіндік қорытынды жасайды.",
    createDigest: "Қорытынды жасау",
    digestCreating: "Жасалуда…",
    independentHistory: "Тәуелсіз тарих",
    reports: "Есептер",
    openLibrary: "Есептерде ашу",
    ingestion: "Деректерді жүктеу",
    refresh: "Жаңарту",
    searchReports: "Есептерден іздеу…",
    filterAll: "Барлығы",
    filterDecision: "Шешімдер",
    filterData: "Деректер",
    decisionShort: "Шешім",
    digestShort: "Деректер",
    modelLabel: "Модель",
    examplesToggle: "Үлгілер",
    hideErrors: "Қателерді жасыру",
    errorBadge: "Қате",
    open: "Ашу",
    delete: "Жою",
    noSummary: "Қысқаша мазмұн жоқ",
    nothingFound: "Ештеңе табылмады.",
    confirmDeleteChat:
      "Бұл чатты жою керек пе? Оның есептері есептер кітапханасында қалады.",
    confirmDeleteReport:
      "Бұл есепті жою керек пе? Ол чаттан да, есептер кітапханасынан да жойылады.",
    dataSummaryChat: "Деректер қорытындысы",
    copyFailed: "Есепті көшіру мүмкін болмады.",
    renameChat: "Чат атауын өзгерту",
    renameChatPrompt: "Чаттың жаңа атауы",
    evidenceAnalysis: "Жауап қалай алынды",
    storesUsed: "Дереккөздер",
    sufficiency: "Жеткіліктілік",
    retrievalTrace: "Деректерді алу бағыты",
    evidenceItems: "evidence элементі",
    evidence: "Дәлелдер",
    conflict: "Қайшылық",
    scientificTrace: "Тұжырымдар, дәлелдер, есептеулер және дереккөздер",
    supportNotice: "PARTIALLY_SUPPORTED дәлелдерге сілтемелердің дұрыстығын растайды, бірақ тұжырым мағынасын автоматты түрде тексермейді.",
    computation: "Есептеу",
    source: "дереккөз",
    notSpecified: "көрсетілмеген",
    records: "жазба",
  },
  en: {
    eyebrowAgents: "AI Agents",
    chats: "Chats",
    newChat: "+ New",
    reportsCount: "{{count}} report(s)",
    deleteChatTitle: "Delete chat and keep reports",
    chatDeleteHint: "Deleting a chat does not delete saved reports.",
    currentChat: "Current chat",
    newChatTitle: "New chat",
    decisionAgent: "Decision Agent",
    dataDigest: "Data Digest",
    close: "Close",
    copyMarkdown: "Copy Markdown",
    openChat: "Open chat",
    deleteReport: "Delete report",
    request: "Request",
    technicalSources: "Technical sources",
    startAnalysis: "Ask a question about basin data",
    startAnalysisDescription:
      "Analyse hydrological stations, hydropower plants, satellite observations, and weather forecasts with source citations.",
    openSeparately: "Open separately",
    collapse: "Collapse",
    expand: "Expand",
    reportReady: "Report generated.",
    digestRequest: "Create a data digest",
    decisionThinking:
      "Collecting evidence from DWH and GraphDB and preparing the report…",
    digestThinking:
      "Calculating data status and preparing the digest…",
    decisionPlaceholder:
      "Ask Decision Agent about data, trends, risks, entities, or relationships…",
    sendHint: "Enter — send, Shift+Enter — new line",
    send: "Send",
    analyzing: "Analyzing…",
    digestDescription:
      "The backend calculates DWH/GraphDB statistics first; Claude only writes the narrative digest.",
    createDigest: "Create digest",
    digestCreating: "Creating…",
    independentHistory: "Independent history",
    reports: "Reports",
    openLibrary: "Open in reports",
    ingestion: "Data ingestion",
    refresh: "Refresh",
    searchReports: "Search reports…",
    filterAll: "All",
    filterDecision: "Decisions",
    filterData: "Data",
    decisionShort: "Decision",
    digestShort: "Data",
    modelLabel: "Model",
    examplesToggle: "Examples",
    hideErrors: "Hide errors",
    errorBadge: "Error",
    open: "Open",
    delete: "Delete",
    noSummary: "No summary",
    nothingFound: "Nothing found.",
    confirmDeleteChat:
      "Delete this chat? Its reports will remain in the report library.",
    confirmDeleteReport:
      "Delete this report? It will disappear from both the chat and the report library.",
    dataSummaryChat: "Data digest",
    copyFailed: "Could not copy the report.",
    renameChat: "Rename chat",
    renameChatPrompt: "New chat title",
    evidenceAnalysis: "How the answer was obtained",
    storesUsed: "Sources",
    sufficiency: "Sufficiency",
    retrievalTrace: "Retrieval route",
    evidenceItems: "evidence items",
    evidence: "Evidence",
    conflict: "Conflict",
    scientificTrace: "Claims, evidence, computations, and sources",
    supportNotice: "PARTIALLY_SUPPORTED validates evidence references but does not automatically verify the meaning of a claim.",
    computation: "Computation",
    source: "source",
    notSpecified: "not specified",
    records: "records",
  },
} as const;


export function ensureWorkspaceTranslations(
  i18n: ReturnType<
    typeof useTranslation
  >["i18n"],
) {
  (
    Object.entries(
      AGENT_WORKSPACE_I18N,
    ) as [
      keyof typeof AGENT_WORKSPACE_I18N,
      typeof AGENT_WORKSPACE_I18N.ru,
    ][]
  ).forEach(
    ([
      language,
      bundle,
    ]) => {
      if (
        !i18n.hasResourceBundle(
          language,
          "translation",
        )
      ) {
        i18n.addResourceBundle(
          language,
          "translation",
          {
            agentWorkspace:
              bundle,
          },
          true,
          true,
        );
        return;
      }

      i18n.addResourceBundle(
        language,
        "translation",
        {
          agentWorkspace:
            bundle,
        },
        true,
        true,
      );
    },
  );
}


export function formatDate(
  value:
    | string
    | null
    | undefined,
  language: string,
  _short = false,
) {
  return formatDateTime(value, normalizeUiLang(language));
}

export function isReportError(report: AgentReport): boolean {
  const status = String((report as unknown as { status?: string }).status || "").toLowerCase();
  if (status === "error" || status === "failed") return true;
  const rawTitle = String(report.title || "").trim().toLowerCase();
  const rawSummary = String(report.summary || "").trim().toLowerCase();
  return rawTitle === "ошибка" || rawTitle === "error" || rawSummary === "ошибка" || rawSummary.startsWith("ошибка:");
}

export function formatReportDisplayTitle(
  report: AgentReport,
  digestFallback: string,
): string {
  const cleanedRaw = String(report.title || "")
    .replace(/\s*[—–-]\s*\d{4}-\d{2}-\d{2}(?:[ T]\d{2}:\d{2}(?::\d{2})?)?\s*$/u, "")
    .trim();
  const stubTitles = new Set([
    "",
    "аналитическое решение",
    "ответ",
    "ошибка",
    "error",
    "decision report",
    "сводка данных",
    "data digest",
  ]);
  if (!stubTitles.has(cleanedRaw.toLowerCase())) {
    return cleanedRaw.length > 84 ? `${cleanedRaw.slice(0, 81).trimEnd()}…` : cleanedRaw;
  }
  const q = (reportQuestion(report, digestFallback) || "").replace(/\s+/g, " ").trim();
  if (q && q.toLowerCase() !== digestFallback.toLowerCase()) {
    return q.length > 76 ? `${q.slice(0, 73).trimEnd()}…` : q;
  }
  const summaryLine = String(report.summary || report.content_markdown || "")
    .split(/\r?\n/)
    .map((line) => line.replace(/^[#>*\-\s]+/, "").trim())
    .find((line) => line.length >= 6 && !stubTitles.has(line.toLowerCase()));
  if (summaryLine) {
    return summaryLine.length > 76 ? `${summaryLine.slice(0, 73).trimEnd()}…` : summaryLine;
  }
  return cleanedRaw || digestFallback;
}

export function formatReportDisplaySummary(
  report: AgentReport,
  noSummary: string,
): string {
  const raw = String(report.summary || "")
    .replace(/^[#>*\-\s]+/gm, "")
    .replace(/\s+/g, " ")
    .trim();
  if (!raw || raw.toLowerCase() === "ответ" || raw.toLowerCase() === "ошибка") {
    return noSummary;
  }
  return raw.length > 140 ? `${raw.slice(0, 137).trimEnd()}…` : raw;
}


function normalizeMarkdown(
  value: string,
) {
  return (value || "")
    .replace(
      /^\\(#{1,6}\s)/gm,
      "$1",
    )
    .replace(
      /\\\*\*/g,
      "**",
    )
    .replace(
      /\\`/g,
      "`",
    );
}


function inlineNodes(
  value: string,
  keyPrefix: string,
): ReactNode[] {
  const tokens =
    value.split(
      /(\*\*[^*]+\*\*|`[^`]+`|\[[^\]]+\]\([^)]+\))/g,
    );

  return tokens.map(
    (
      token,
      index,
    ) => {
      const key =
        `${keyPrefix}-${index}`;

      if (
        token.startsWith("**")
        && token.endsWith("**")
      ) {
        return (
          <strong key={key}>
            {token.slice(2, -2)}
          </strong>
        );
      }

      if (
        token.startsWith("`")
        && token.endsWith("`")
      ) {
        return (
          <code key={key}>
            {token.slice(1, -1)}
          </code>
        );
      }

      const link =
        token.match(
          /^\[([^\]]+)\]\(([^)]+)\)$/,
        );

      if (link) {
        return (
          <a
            key={key}
            href={link[2]}
            target="_blank"
            rel="noreferrer"
          >
            {link[1]}
          </a>
        );
      }

      return (
        <Fragment key={key}>
          {token}
        </Fragment>
      );
    },
  );
}


function isTableDivider(
  line: string,
) {
  const cells =
    line
      .trim()
      .replace(/^\|/, "")
      .replace(/\|$/, "")
      .split("|")
      .map(
        (cell) =>
          cell.trim(),
      );

  return (
    cells.length > 0
    && cells.every(
      (cell) =>
        /^:?-{3,}:?$/.test(
          cell,
        ),
    )
  );
}


function tableCells(
  line: string,
) {
  return line
    .trim()
    .replace(/^\|/, "")
    .replace(/\|$/, "")
    .split("|")
    .map(
      (cell) =>
        cell.trim(),
    );
}


function MarkdownReport({
  markdown,
}: {
  markdown: string;
}) {
  const lines =
    normalizeMarkdown(
      markdown,
    )
      .replace(
        /\r\n?/g,
        "\n",
      )
      .split("\n");

  const output:
    ReactNode[] = [];

  let i = 0;

  while (
    i < lines.length
  ) {
    const line =
      lines[i];

    if (
      !line.trim()
    ) {
      i += 1;
      continue;
    }

    if (
      line.trim().startsWith(
        "```",
      )
    ) {
      const language =
        line
          .trim()
          .slice(3)
          .trim();

      const body:
        string[] = [];

      i += 1;

      while (
        i < lines.length
        && !lines[i]
          .trim()
          .startsWith(
            "```",
          )
      ) {
        body.push(
          lines[i],
        );
        i += 1;
      }

      if (
        i < lines.length
      ) {
        i += 1;
      }

      output.push(
        <pre
          key={
            `code-${i}`
          }
          data-language={
            language || undefined
          }
        >
          <code>
            {body.join("\n")}
          </code>
        </pre>,
      );
      continue;
    }

    const heading =
      line.match(
        /^(#{1,6})\s+(.+)$/,
      );

    if (heading) {
      const level =
        Math.min(
          3,
          heading[1].length,
        );

      const content =
        inlineNodes(
          heading[2],
          `h-${i}`,
        );

      output.push(
        level === 1
          ? (
            <h1 key={`h-${i}`}>
              {content}
            </h1>
          )
          : level === 2
            ? (
              <h2 key={`h-${i}`}>
                {content}
              </h2>
            )
            : (
              <h3 key={`h-${i}`}>
                {content}
              </h3>
            ),
      );

      i += 1;
      continue;
    }

    if (
      i + 1
      < lines.length
      && line.includes("|")
      && isTableDivider(
        lines[i + 1],
      )
    ) {
      const header =
        tableCells(
          line,
        );

      const rows:
        string[][] = [];

      i += 2;

      while (
        i < lines.length
        && lines[i]
          .trim()
          .includes("|")
        && lines[i].trim()
      ) {
        rows.push(
          tableCells(
            lines[i],
          ),
        );
        i += 1;
      }

      output.push(
        <div
          className="aw-table-wrap"
          key={
            `table-${i}`
          }
        >
          <table>
            <thead>
              <tr>
                {header.map(
                  (
                    cell,
                    index,
                  ) => (
                    <th
                      key={
                        `th-${index}`
                      }
                    >
                      {inlineNodes(
                        cell,
                        `th-${index}`,
                      )}
                    </th>
                  ),
                )}
              </tr>
            </thead>

            <tbody>
              {rows.map(
                (
                  row,
                  rowIndex,
                ) => (
                  <tr
                    key={
                      `tr-${rowIndex}`
                    }
                  >
                    {header.map(
                      (
                        _,
                        cellIndex,
                      ) => (
                        <td
                          key={
                            `td-${rowIndex}-${cellIndex}`
                          }
                        >
                          {inlineNodes(
                            row[
                              cellIndex
                            ] || "",
                            `td-${rowIndex}-${cellIndex}`,
                          )}
                        </td>
                      ),
                    )}
                  </tr>
                ),
              )}
            </tbody>
          </table>
        </div>,
      );
      continue;
    }

    if (
      /^[-*]\s+/.test(
        line.trim(),
      )
    ) {
      const items:
        string[] = [];

      while (
        i < lines.length
        && /^[-*]\s+/.test(
          lines[i].trim(),
        )
      ) {
        items.push(
          lines[i]
            .trim()
            .replace(
              /^[-*]\s+/,
              "",
            ),
        );
        i += 1;
      }

      output.push(
        <ul
          key={`ul-${i}`}
        >
          {items.map(
            (
              item,
              index,
            ) => (
              <li
                key={
                  `li-${index}`
                }
              >
                {inlineNodes(
                  item,
                  `li-${index}`,
                )}
              </li>
            ),
          )}
        </ul>,
      );
      continue;
    }

    if (
      /^\d+\.\s+/.test(
        line.trim(),
      )
    ) {
      const items:
        string[] = [];

      while (
        i < lines.length
        && /^\d+\.\s+/.test(
          lines[i].trim(),
        )
      ) {
        items.push(
          lines[i]
            .trim()
            .replace(
              /^\d+\.\s+/,
              "",
            ),
        );
        i += 1;
      }

      output.push(
        <ol
          key={`ol-${i}`}
        >
          {items.map(
            (
              item,
              index,
            ) => (
              <li
                key={
                  `oli-${index}`
                }
              >
                {inlineNodes(
                  item,
                  `oli-${index}`,
                )}
              </li>
            ),
          )}
        </ol>,
      );
      continue;
    }

    if (
      line.trim()
        .startsWith(">")
    ) {
      const body:
        string[] = [];

      while (
        i < lines.length
        && lines[i]
          .trim()
          .startsWith(">")
      ) {
        body.push(
          lines[i]
            .trim()
            .replace(
              /^>\s?/,
              "",
            ),
        );
        i += 1;
      }

      output.push(
        <blockquote
          key={
            `quote-${i}`
          }
        >
          {inlineNodes(
            body.join(" "),
            `quote-${i}`,
          )}
        </blockquote>,
      );
      continue;
    }

    if (
      /^---+$/.test(
        line.trim(),
      )
    ) {
      output.push(
        <hr
          key={`hr-${i}`}
        />,
      );
      i += 1;
      continue;
    }

    const paragraph:
      string[] = [
        line.trim(),
      ];

    i += 1;

    while (
      i < lines.length
      && lines[i].trim()
      && !/^(#{1,6})\s+/.test(
        lines[i],
      )
      && !/^[-*]\s+/.test(
        lines[i].trim(),
      )
      && !/^\d+\.\s+/.test(
        lines[i].trim(),
      )
      && !lines[i]
        .trim()
        .startsWith(
          "```",
        )
      && !lines[i]
        .trim()
        .startsWith(">")
      && !(
        i + 1
        < lines.length
        && lines[i].includes("|")
        && isTableDivider(
          lines[i + 1],
        )
      )
    ) {
      paragraph.push(
        lines[i].trim(),
      );
      i += 1;
    }

    output.push(
      <p
        key={`p-${i}`}
      >
        {inlineNodes(
          paragraph.join(" "),
          `p-${i}`,
        )}
      </p>,
    );
  }

  return (
    <div className="aw-markdown">
      {output}
    </div>
  );
}


export function reportQuestion(
  report: AgentReport,
  digestFallback: string,
) {
  const content =
    report.content_json || {};

  const question =
    content["question"];

  if (
    typeof question
      === "string"
    && question.trim()
  ) {
    return question.trim();
  }

  if (
    report.report_type
      === "data_digest"
  ) {
    return digestFallback;
  }

  return null;
}


function EvidenceTrace({
  report,
}: {
  report: AgentReport;
}) {
  const { t } = useTranslation();
  const tr = (key: string) =>
    t(`agentWorkspace.${key}`);
  const root = report.content_json as Record<string, unknown>;
  const evidence = root?.["evidence"] as Record<string, unknown> | undefined;
  const adaptive = evidence?.["adaptive_evidence"] as Record<string, unknown> | undefined;
  const plan = adaptive?.["retrieval_plan"] as Record<string, unknown> | undefined;
  const coverage = adaptive?.["coverage"] as Record<string, unknown> | undefined;
  const steps = Array.isArray(plan?.["steps"])
    ? plan["steps"] as Record<string, unknown>[]
    : [];
  const statuses = Array.isArray(coverage?.["requirements"])
    ? coverage["requirements"] as Record<string, unknown>[]
    : [];
  const evidenceItems = Array.isArray(adaptive?.["evidence_items"])
    ? adaptive["evidence_items"] as unknown[]
    : [];
  const computations = Array.isArray(adaptive?.["computations"])
    ? adaptive["computations"] as Record<string, unknown>[] : [];
  const claims = Array.isArray(adaptive?.["claim_evidence_links"])
    ? adaptive["claim_evidence_links"] as Record<string, unknown>[] : [];
  const conflicts = Array.isArray(adaptive?.["conflicts"])
    ? adaptive["conflicts"] as Record<string, unknown>[] : [];
  const evidenceById = new Map(evidenceItems.map((item) => {
    const record = item as Record<string, unknown>;
    return [String(record["evidence_id"]), record] as const;
  }));

  if (!steps.length && !coverage?.["decision"]) {
    return null;
  }

  const stores = Array.from(new Set(
    steps
      .map((step) => String(step["store"] || ""))
      .filter(Boolean),
  ));

  return (
    <details className="aw-evidence-trace">
      <summary>
        <span>{tr("evidenceAnalysis")}</span>
        <strong className={`aw-decision aw-decision-${String(coverage?.["decision"] || "partial").toLowerCase()}`}>
          {String(coverage?.["decision"] || "PARTIAL")}
        </strong>
      </summary>

      <div className="aw-evidence-overview">
        <div>
          <span>{tr("storesUsed")}</span>
          <strong>{stores.join(" · ") || "—"}</strong>
        </div>
        <div>
          <span>{tr("sufficiency")}</span>
          <strong>{String(coverage?.["decision"] || "—")}</strong>
        </div>
        <div>
          <span>{tr("evidence")}</span>
          <strong>{evidenceItems.length} {tr("evidenceItems")}</strong>
        </div>
      </div>

      {statuses.length > 0 && (
        <div className="aw-coverage-grid">
          {statuses.map((item, index) => (
            <div key={`${String(item["requirement_id"])}-${index}`}>
              <span>{String(item["evidence_type"] || item["requirement_id"] || "evidence")}</span>
              <strong>{String(item["status"] || "MISSING")}</strong>
            </div>
          ))}
        </div>
      )}

      {!!conflicts.length && <div className="aw-coverage-grid">
        {conflicts.map((item) => <div key={String(item["conflict_id"])}>
          <strong>{tr("conflict")}: {String(item["conflict_type"] || "")}</strong>
          <span>{String(item["requirement_id"])} · {String(item["resolution_status"] || "UNRESOLVED")}</span>
        </div>)}
      </div>}

      {!!claims.length && <details className="aw-scientific-trace">
        <summary>{tr("scientificTrace")}</summary>
        <small>{tr("supportNotice")}</small>
        {claims.map((claim) => {
          const ids = Array.isArray(claim["evidence_ids"]) ? claim["evidence_ids"] as string[] : [];
          const computation = computations.find((item) => item["computation_id"] === claim["computation_id"]);
          return <div className="aw-claim-trace" key={String(claim["claim_id"])}>
            <strong>{String(claim["text"] || "")}</strong>
            <small>{String(claim["epistemic_type"] || "INTERPRETED")} · {String(claim["support_status"] || "UNSUPPORTED")}</small>
            {computation && <p>{tr("computation")}: {String(computation["operation"])} = {String(computation["output_value"])} {String(computation["unit"] || "")} · {String(computation["computation_id"])}</p>}
            {ids.map((id) => {
              const item = evidenceById.get(id);
              const range = item?.["time_range"] as Record<string, unknown> | undefined;
              return <p key={id}>{id} · {String(item?.["store"] || "")} · {tr("source")}: {String(item?.["source_id"] || tr("notSpecified"))}{range?.["start"] ? ` · ${String(range["start"])} — ${String(range["end"] || "?")}` : ""}</p>;
            })}
          </div>;
        })}
      </details>}

      <div className="aw-trace-title">{tr("retrievalTrace")}</div>
      <ol className="aw-trace-steps">
        {steps.map((step, index) => (
          <li key={String(step["id"] || index)}>
            <div>
              <strong>{String(step["store"] || step["operation"] || "step")}</strong>
              <span>{String(step["status"] || "PENDING")}</span>
            </div>
            <p>{String(step["goal"] || "")}</p>
            <small>
              {Number(step["records_retrieved"] || 0)} {tr("records")} · {Number(step["evidence_count"] || 0)} {tr("evidence")}
            </small>
          </li>
        ))}
      </ol>
    </details>
  );
}


export function ReportDrawer({
  report,
  threads,
  onClose,
  onDelete,
  onGoToThread,
  onOpenLibrary,
}: {
  report: AgentReport;
  threads: AgentThread[];
  onClose: () => void;
  onDelete: (
    report: AgentReport,
  ) => void;
  onGoToThread: (
    threadId: number,
  ) => void;
  onOpenLibrary?: (reportId: number) => void;
}) {
  const {
    t,
    i18n,
  } = useTranslation();

  ensureWorkspaceTranslations(
    i18n,
  );

  const tr =
    (key: string, options?: Record<string, unknown>) =>
      t(
        `agentWorkspace.${key}`,
        options,
      );

  const drawerRef = useRef<HTMLElement>(null);
  useEffect(() => {
    const previous = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    const drawer = drawerRef.current;
    const focusable = () => Array.from(drawer?.querySelectorAll<HTMLElement>(
      'button:not([disabled]), a[href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])',
    ) ?? []).filter((element) => element.getClientRects().length > 0);
    focusable()[0]?.focus();
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") { event.preventDefault(); onClose(); return; }
      if (event.key !== "Tab") return;
      const items = focusable();
      if (!items.length) { event.preventDefault(); return; }
      const first = items[0], last = items[items.length - 1];
      if (event.shiftKey && (document.activeElement === first || !drawer?.contains(document.activeElement))) { event.preventDefault(); last.focus(); }
      else if (!event.shiftKey && (document.activeElement === last || !drawer?.contains(document.activeElement))) { event.preventDefault(); first.focus(); }
    };
    document.addEventListener("keydown", onKeyDown);
    return () => { document.removeEventListener("keydown", onKeyDown); previous?.focus(); };
  }, []);

  const question =
    reportQuestion(
      report,
      tr("digestRequest"),
    );

  const threadExists =
    report.thread_id != null
    && threads.some(
      (item) =>
        item.id
        === report.thread_id,
    );

  const label =
    report.report_type
      === "decision"
      ? tr(
          "decisionAgent",
        )
      : report.report_type === "ingestion" ? tr("ingestion") : tr(
          "dataDigest",
        );

  async function copyReport() {
    try {
      await navigator.clipboard
        .writeText(
          report.content_markdown,
        );
    } catch {
      window.alert(
        tr("copyFailed"),
      );
    }
  }

  return createPortal(
    <div
      className="aw-drawer-backdrop"
      onMouseDown={onClose}
    >
      <aside
        className="aw-drawer"
        ref={drawerRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby="agent-report-dialog-title"
        onMouseDown={(event) =>
          event.stopPropagation()
        }
      >
        <header className="aw-drawer-header">
          <div>
            <div className="aw-eyebrow">
              {label}
              {" · "}
              {report.provider}
              {report.model
                ? ` · ${report.model}`
                : ""}
            </div>

            <h2 id="agent-report-dialog-title">
              {formatReportDisplayTitle(report, tr("digestRequest"))}
            </h2>

            <div className="aw-meta">
              {formatDate(
                report.generated_at,
                i18n.resolvedLanguage
                  || i18n.language,
              )}
              {" · "}
              {report.status}
            </div>
          </div>

          <button
            className="aw-icon-button"
            onClick={onClose}
            title={
              tr("close")
            }
            type="button"
          >
            ×
          </button>
        </header>

        <div className="aw-drawer-actions">
          <button
            className="aw-button"
            onClick={() =>
              void copyReport()
            }
            type="button"
          >
            {tr(
              "copyMarkdown",
            )}
          </button>

          {threadExists
            && report.thread_id
              != null
            && (
              <button
                className="aw-button"
                onClick={() =>
                  onGoToThread(
                    report.thread_id!,
                  )
                }
                type="button"
              >
                {tr(
                  "openChat",
                )}
              </button>
            )}

          {onOpenLibrary && <button className="aw-button" type="button" onClick={() => onOpenLibrary(report.id)}>{tr("openLibrary")}</button>}

          <button
            className="aw-button aw-button-danger"
            onClick={() =>
              onDelete(report)
            }
            type="button"
          >
            {tr(
              "deleteReport",
            )}
          </button>
        </div>

        <div className="aw-drawer-scroll">
          {question && (
            <section className="aw-report-question">
              <div className="aw-eyebrow">
                {tr(
                  "request",
                )}
              </div>
              <div>
                {question}
              </div>
            </section>
          )}

          <MarkdownReport
            markdown={
              report.content_markdown
            }
          />

          <SurfaceAreaAttachments content={report.content_json} />
          <RiverStatisticsAttachment content={report.content_json} />
          <AgentGeoJsonAttachment content={report.content_json} title={report.title} />
          <EvidenceTrace report={report} />

          {report.source_refs_json
            ?.length > 0
            && (
            <details className="aw-sources">
              <summary>
                {tr(
                  "technicalSources",
                )}
              </summary>
              <pre>
                {JSON.stringify(
                  report.source_refs_json,
                  null,
                  2,
                )}
              </pre>
            </details>
          )}
        </div>
      </aside>
    </div>,
    document.body,
  );
}


export default function AgentWorkspace() {
  const navigate = useNavigate();
  const {
    t,
    i18n,
  } = useTranslation();

  ensureWorkspaceTranslations(
    i18n,
  );

  const tr =
    (
      key: string,
      options?: Record<string, unknown>,
    ) =>
      t(
        `agentWorkspace.${key}`,
        options,
      );

  const language =
    i18n.resolvedLanguage
    || i18n.language;

  const promptExamples = useMemo(
    () => getAgentPromptExamples(language),
    [language],
  );

  const promptExamplesLabel = getAgentPromptExamplesLabel(language);

  const [
    status,
    setStatus,
  ] = useState<
    AgentStatus | null
  >(null);

  const [
    threads,
    setThreads,
  ] = useState<
    AgentThread[]
  >([]);

  const [
    currentThreadId,
    setCurrentThreadId,
  ] = useState<
    number | null
  >(null);

  const [
    messages,
    setMessages,
  ] = useState<
    AgentReport[]
  >([]);

  const [
    allReports,
    setAllReports,
  ] = useState<
    AgentReport[]
  >([]);
  const [reportRefreshing, setReportRefreshing] = useState(false);
  const [reportRefreshError, setReportRefreshError] = useState("");
  const [, setDataSnapshotId] = useState<string | null>(null);

  async function refreshReportLibrary() {
    if (reportRefreshing) return;
    setReportRefreshing(true);
    setReportRefreshError("");
    try {
      const results = await Promise.allSettled([
        agentHubApi.reports(), agentHubApi.snapshot(),
        agentHubApi.ingestionStatus(), agentHubApi.runs(), analyticsApi.sources(),
        analyticsApi.catalog(), analyticsApi.graph(), mapApi.features(),
      ]);
      if (results[0].status === "fulfilled") {
        const reports = results[0].value;
        setAllReports(reports);
        setSelectedReport((current) => current
          ? reports.find((item) => item.id === current.id) ?? null : null);
      }
      if (results[1].status === "fulfilled") setDataSnapshotId(results[1].value.snapshot_id);
      const failed = results.map((result, index) => result.status === "rejected"
        ? ["reports", "snapshot", "ingestion status", "ingestion jobs", "source registry", "Data Lake", "GraphDB", "map"][index] : null)
        .filter(Boolean);
      if (results[6].status === "fulfilled" && !results[6].value.data?.available) failed.push("GraphDB");
      if (failed.length) setReportRefreshError(`Refresh failed: ${failed.join(", ")}`);
      window.dispatchEvent(new Event("ai-energy:data-refresh"));
    } finally {
      setReportRefreshing(false);
    }
  }

  const [
    activeAgent,
    setActiveAgent,
  ] = useState<AgentMode>(
    "decision",
  );

  const [decisionModel, setDecisionModel] = useState<DecisionModel>(() => {
    const stored = localStorage.getItem("ai-su:decision-model");
    return stored === "ai_su_local" ? stored : "ai_su_local";
  });

  useEffect(() => {
    localStorage.setItem("ai-su:decision-model", decisionModel);
  }, [decisionModel]);

  const [
    reportFilter,
    setReportFilter,
  ] = useState<ReportFilter>(
    "all",
  );

  const [
    reportSearch,
    setReportSearch,
  ] = useState("");

  const [hideReportErrors, setHideReportErrors] = useState(false);
  const [libraryOpen, setLibraryOpen] = useState(true);
  const [examplesOpen, setExamplesOpen] = useState(false);

  const [
    question,
    setQuestion,
  ] = useState(() => {
    try {
      return new URLSearchParams(window.location.search).get("prompt") || "";
    } catch {
      return "";
    }
  });
  const [waterContext, setWaterContext] = useState<WaterAgentContext | null>(null);

  useEffect(() => {
    const context = takeWaterAgentContext();
    if (!context) return;
    setWaterContext(context);
    setQuestion(suggestedWaterQuestion(context));
    window.requestAnimationFrame(() => {
      document.querySelector<HTMLTextAreaElement>(".aw-composer textarea")?.focus();
    });
  }, []);

  const [
    loading,
    setLoading,
  ] = useState(false);

  const [
    pending,
    setPending,
  ] = useState<
    PendingMessage | null
  >(null);

  const [
    error,
    setError,
  ] = useState("");

  const [
    selectedReport,
    setSelectedReport,
  ] = useState<
    AgentReport | null
  >(null);

  const [
    expanded,
    setExpanded,
  ] = useState<
    Set<number>
  >(
    new Set(),
  );

  const awViewportRefV23 =
    useRef<HTMLDivElement | null>(
      null,
    );

  const chatBottomRef =
    useRef<HTMLDivElement | null>(
      null,
    );

  const chatRef =
    useRef<HTMLElement | null>(
      null,
    );

  const composerRef =
    useRef<HTMLElement | null>(
      null,
    );

  useEffect(() => {
    const page = awViewportRefV23.current;

    if (!page) {
      return;
    }

    let frame = 0;

    const syncWorkspaceHeightV23 = () => {
      cancelAnimationFrame(frame);

      frame = requestAnimationFrame(() => {
        const rect = page.getBoundingClientRect();
        const viewportHeight =
          window.visualViewport?.height ?? window.innerHeight;
        const available = Math.max(
          420,
          Math.floor(
            viewportHeight - Math.max(0, rect.top) - 6,
          ),
        );

        page.style.setProperty(
          "--aw-live-height",
          `${available}px`,
        );
      });
    };

    syncWorkspaceHeightV23();
    window.addEventListener("resize", syncWorkspaceHeightV23);
    window.visualViewport?.addEventListener(
      "resize",
      syncWorkspaceHeightV23,
    );

    const observer = new ResizeObserver(syncWorkspaceHeightV23);

    if (page.parentElement) {
      observer.observe(page.parentElement);
    }

    return () => {
      cancelAnimationFrame(frame);
      observer.disconnect();
      window.removeEventListener("resize", syncWorkspaceHeightV23);
      window.visualViewport?.removeEventListener(
        "resize",
        syncWorkspaceHeightV23,
      );
    };
  }, []);


  async function loadReports() {
    const items =
      await agentHubApi.reports();

    setAllReports(items);

    if (selectedReport) {
      const fresh =
        items.find(
          (item) =>
            item.id
            === selectedReport.id,
        );

      if (fresh) {
        setSelectedReport(
          fresh,
        );
      }
    }

    return items;
  }


  async function loadThread(
    threadId: number,
  ) {
    const items =
      await agentHubApi.threadReports(
        threadId,
      );

    setMessages(items);

    if (items.length) {
      setExpanded(
        new Set([
          items[
            items.length - 1
          ].id,
        ]),
      );
    } else {
      setExpanded(
        new Set(),
      );
    }
  }


  async function refreshThreads() {
    const items =
      await agentHubApi.threads();

    setThreads(items);

    return items;
  }


  async function ensureInitialThread(
    existing: AgentThread[],
  ) {
    if (existing.length) {
      return existing[0];
    }

    return agentHubApi
      .createThread(
        tr(
          "newChatTitle",
        ),
      );
  }


  async function bootstrap() {
    setError("");

    try {
      const [
        statusValue,
        threadValues,
        reportValues,
      ] = await Promise.all([
        agentHubApi.status(),
        agentHubApi.threads(),
        agentHubApi.reports(),
      ]);

      setStatus(
        statusValue,
      );
      const selectedModel = statusValue.decision_models.options.find(
        (option) => option.id === decisionModel,
      );
      if (!selectedModel?.configured || !selectedModel.available) {
        const fallbackModel = statusValue.decision_models.options.find(
          (option) => option.configured && option.available,
        );
        if (fallbackModel) setDecisionModel(fallbackModel.id);
      }
      setAllReports(
        reportValues,
      );

      const requestedThreadId = Number(new URLSearchParams(window.location.search).get("thread"));
      const selected = threadValues.find((thread) => thread.id === requestedThreadId)
        ?? await ensureInitialThread(threadValues);

      const finalThreads =
        threadValues.length
          ? threadValues
          : [selected];

      setThreads(
        finalThreads,
      );
      setCurrentThreadId(
        selected.id,
      );

      await loadThread(
        selected.id,
      );

    } catch (cause) {
      setError(
        cause instanceof Error
          ? cause.message
          : String(cause),
      );
    }
  }


  useEffect(() => {
    void bootstrap();
  }, []);


  useEffect(() => {
    chatBottomRef.current
      ?.scrollIntoView({
        behavior: "smooth",
        block: "end",
      });
  }, [
    messages,
    pending,
  ]);


  useEffect(() => {
    const chat =
      chatRef.current;

    const composer =
      composerRef.current;

    if (
      !chat
      || !composer
    ) {
      return;
    }

    const syncComposerHeight =
      () => {
        const height =
          Math.ceil(
            composer
              .getBoundingClientRect()
              .height,
          );

        chat.style.setProperty(
          "--aw-composer-height",
          `${height}px`,
        );
      };

    syncComposerHeight();

    const observer =
      new ResizeObserver(
        syncComposerHeight,
      );

    observer.observe(
      composer,
    );

    window.addEventListener(
      "resize",
      syncComposerHeight,
    );

    return () => {
      observer.disconnect();

      window.removeEventListener(
        "resize",
        syncComposerHeight,
      );
    };
  }, [
    activeAgent,
    language,
  ]);


  const currentThread =
    useMemo(
      () =>
        threads.find(
          (item) =>
            item.id
            === currentThreadId,
        ) || null,
      [
        threads,
        currentThreadId,
      ],
    );


  const visibleReports =
    useMemo(
      () => {
        const query =
          reportSearch
            .trim()
            .toLowerCase();

        return allReports.filter(
          (item) => {
            if (
              reportFilter
                !== "all"
              && item.report_type
                !== reportFilter
            ) {
              return false;
            }

            if (hideReportErrors && isReportError(item)) {
              return false;
            }

            if (!query) {
              return true;
            }

            const q =
              reportQuestion(
                item,
                tr(
                  "digestRequest",
                ),
              )
              || "";

            const haystack = [
              item.title,
              item.summary || "",
              q,
              item.agent_name,
              item.provider,
              item.model || "",
            ]
              .join(" ")
              .toLowerCase();

            return haystack.includes(
              query,
            );
          },
        );
      },
      [
        allReports,
        reportFilter,
        reportSearch,
        hideReportErrors,
        language,
      ],
    );


  async function selectThread(
    threadId: number,
  ) {
    setCurrentThreadId(
      threadId,
    );
    setError("");

    try {
      await loadThread(
        threadId,
      );
    } catch (cause) {
      setError(
        cause instanceof Error
          ? cause.message
          : String(cause),
      );
    }
  }


  async function newThread() {
    if (loading) {
      return;
    }

    setError("");

    try {
      const created =
        await agentHubApi.createThread(
          tr(
            "newChatTitle",
          ),
        );

      setThreads(
        (items) => [
          created,
          ...items,
        ],
      );

      setCurrentThreadId(
        created.id,
      );
      setMessages([]);
      setQuestion("");
      setPending(null);
      setExpanded(
        new Set(),
      );
      setActiveAgent(
        "decision",
      );

    } catch (cause) {
      setError(
        cause instanceof Error
          ? cause.message
          : String(cause),
      );
    }
  }


  async function renameThread(
    event:
      React.MouseEvent,
    thread: AgentThread,
  ) {
    event.stopPropagation();

    const nextTitle =
      window.prompt(
        tr(
          "renameChatPrompt",
        ),
        thread.title,
      );

    if (
      nextTitle == null
    ) {
      return;
    }

    const normalized =
      nextTitle
        .trim()
        .replace(
          /\s+/g,
          " ",
        );

    if (
      !normalized
      || normalized
        === thread.title
    ) {
      return;
    }

    try {
      const updated =
        await agentHubApi
          .renameThread(
            thread.id,
            normalized,
          );

      setThreads(
        (items) =>
          items.map(
            (item) =>
              item.id
                === updated.id
                ? {
                    ...item,
                    ...updated,
                  }
                : item,
          ),
      );

    } catch (cause) {
      setError(
        cause instanceof Error
          ? cause.message
          : String(cause),
      );
    }
  }


  async function removeThread(
    event:
      React.MouseEvent,
    thread: AgentThread,
  ) {
    event.stopPropagation();

    if (
      !window.confirm(
        tr(
          "confirmDeleteChat",
        ),
      )
    ) {
      return;
    }

    try {
      await agentHubApi.deleteThread(
        thread.id,
      );

      const remaining =
        await refreshThreads();

      if (
        currentThreadId
        === thread.id
      ) {
        if (remaining.length) {
          setCurrentThreadId(
            remaining[0].id,
          );
          await loadThread(
            remaining[0].id,
          );
        } else {
          const created =
            await agentHubApi.createThread(
              tr(
                "newChatTitle",
              ),
            );

          setThreads([
            created,
          ]);
          setCurrentThreadId(
            created.id,
          );
          setMessages([]);
        }
      }
    } catch (cause) {
      setError(
        cause instanceof Error
          ? cause.message
          : String(cause),
      );
    }
  }


  async function refreshAfterRun(
    threadId: number,
  ) {
    const [
      threadValues,
      reportValues,
      messageValues,
    ] = await Promise.all([
      agentHubApi.threads(),
      agentHubApi.reports(),
      agentHubApi.threadReports(
        threadId,
      ),
    ]);

    setThreads(
      threadValues,
    );
    setAllReports(
      reportValues,
    );
    setMessages(
      messageValues,
    );

    if (messageValues.length) {
      setExpanded(
        new Set([
          messageValues[
            messageValues.length - 1
          ].id,
        ]),
      );
    }
  }


  async function sendDecision() {
    const value =
      question.trim();

    if (
      loading
      || value.length < 3
    ) {
      return;
    }

    let threadId =
      currentThreadId;

    if (
      threadId == null
    ) {
      const created =
        await agentHubApi.createThread(
          tr(
            "newChatTitle",
          ),
        );

      threadId =
        created.id;
      setCurrentThreadId(
        threadId,
      );
      setThreads(
        (items) => [
          created,
          ...items,
        ],
      );
    }

    setQuestion("");
    setPending({
      type: "decision",
      question: value,
    });
    setLoading(true);
    setError("");

    try {
      await agentHubApi.decision(
        value,
        threadId,
        undefined,
        decisionModel,
        waterContext,
      );

      await refreshAfterRun(
        threadId,
      );

    } catch (cause) {
      try {
        await refreshAfterRun(
          threadId,
        );
      } catch {
        // A provider error may happen before refresh is possible.
      }

      setError(
        cause instanceof Error
          ? cause.message
          : String(cause),
      );

    } finally {
      setPending(null);
      setLoading(false);
    }
  }


  async function createDigest() {
    if (loading) {
      return;
    }

    let threadId =
      currentThreadId;

    if (
      threadId == null
    ) {
      const created =
        await agentHubApi.createThread(
          tr(
            "dataSummaryChat",
          ),
        );

      threadId =
        created.id;
      setCurrentThreadId(
        threadId,
      );
      setThreads(
        (items) => [
          created,
          ...items,
        ],
      );
    }

    setPending({
      type: "data_digest",
      question:
        tr(
          "digestRequest",
        ),
    });
    setLoading(true);
    setError("");

    try {
      await agentHubApi.digest(
        threadId,
      );

      await refreshAfterRun(
        threadId,
      );

    } catch (cause) {
      try {
        await refreshAfterRun(
          threadId,
        );
      } catch {
        // no-op
      }

      setError(
        cause instanceof Error
          ? cause.message
          : String(cause),
      );

    } finally {
      setPending(null);
      setLoading(false);
    }
  }


  async function removeReport(
    report: AgentReport,
  ) {
    if (
      !window.confirm(
        tr(
          "confirmDeleteReport",
        ),
      )
    ) {
      return;
    }

    try {
      await agentHubApi.deleteReport(
        report.id,
      );

      if (
        selectedReport?.id
        === report.id
      ) {
        setSelectedReport(
          null,
        );
      }

      await loadReports();

      if (
        currentThreadId != null
      ) {
        await loadThread(
          currentThreadId,
        );
      }

      await refreshThreads();

    } catch (cause) {
      setError(
        cause instanceof Error
          ? cause.message
          : String(cause),
      );
    }
  }


  function toggleExpanded(
    reportId: number,
  ) {
    setExpanded(
      (previous) => {
        const next =
          new Set(previous);

        if (
          next.has(reportId)
        ) {
          next.delete(
            reportId,
          );
        } else {
          next.add(
            reportId,
          );
        }

        return next;
      },
    );
  }


  function handleKeyDown(
    event:
      React.KeyboardEvent<HTMLTextAreaElement>,
  ) {
    if (
      event.key === "Enter"
      && !event.shiftKey
    ) {
      event.preventDefault();
      void sendDecision();
    }
  }


  function goToReportThread(
    threadId: number,
  ) {
    setSelectedReport(
      null,
    );

    void selectThread(
      threadId,
    );
  }


  return (
    <div
      className="aw-page"
      ref={awViewportRefV23}
    >
      <div className={`aw-shell${libraryOpen ? "" : " is-library-collapsed"}`}>
        <aside className="aw-threads">
          <div className="aw-sidebar-header">
            <div>
              <strong>
                {tr(
                  "chats",
                )}
              </strong>
            </div>

            <button
              className="aw-new-chat"
              onClick={() =>
                void newThread()
              }
              disabled={loading}
              type="button"
            >
              {tr(
                "newChat",
              )}
            </button>
          </div>

          <div className="aw-thread-list">
            {threads.map(
              (thread) => (
                <div
                  key={
                    thread.id
                  }
                  className={
                    "aw-thread-row"
                    + (
                      currentThreadId
                        === thread.id
                        ? " active"
                        : ""
                    )
                  }
                >
                  <button
                    className="aw-thread-select"
                    title={thread.title}
                    onClick={() =>
                      void selectThread(
                        thread.id,
                      )
                    }
                    type="button"
                  >
                    <span className="aw-thread-main">
                      <span className="aw-thread-title">
                        {thread.title}
                      </span>

                      <span className="aw-thread-meta">
                        {formatReportsCount(
                          thread.report_count || 0,
                          normalizeUiLang(language),
                        )}
                        {" · "}
                        {formatDate(
                          thread.last_report_at
                            || thread.updated_at,
                          language,
                          true,
                        )}
                      </span>
                    </span>
                  </button>

                  <div className="aw-thread-actions">
                    <button
                      className="aw-thread-action"
                      title={
                        tr(
                          "renameChat",
                        )
                      }
                      onClick={(event) =>
                        void renameThread(
                          event,
                          thread,
                        )
                      }
                      type="button"
                    >
                      ✎
                    </button>

                    <button
                      className="aw-thread-action aw-thread-action-danger"
                      title={
                        tr(
                          "deleteChatTitle",
                        )
                      }
                      onClick={(event) =>
                        void removeThread(
                          event,
                          thread,
                        )
                      }
                      type="button"
                    >
                      ×
                    </button>
                  </div>
                </div>
              ),
            )}
          </div>

          <div className="aw-sidebar-note">
            {tr(
              "chatDeleteHint",
            )}
          </div>
        </aside>


        <main
          className="aw-chat"
          ref={chatRef}
        >
          <header className="aw-chat-header">
            <div className="aw-chat-heading">
              <div className="aw-chat-title-row">
                <h1>
                  {currentThread
                    ?.title
                    || tr(
                      "newChatTitle",
                    )}
                </h1>

                {currentThread && (
                  <button
                    className="aw-title-edit"
                    type="button"
                    title={
                      tr(
                        "renameChat",
                      )
                    }
                    onClick={(event) =>
                      void renameThread(
                        event,
                        currentThread,
                      )
                    }
                  >
                    ✎
                  </button>
                )}
              </div>
            </div>

            <div className="aw-agent-tabs">
              <button
                className={
                  "aw-agent-tab"
                  + (
                    activeAgent
                      === "decision"
                      ? " active"
                      : ""
                  )
                }
                onClick={() =>
                  setActiveAgent(
                    "decision",
                  )
                }
                type="button"
              >
                {tr(
                  "decisionAgent",
                )}
                <span
                  className={
                    "aw-status-dot "
                    + (
                      status
                        ?.decision_agent
                        .configured
                        ? "online"
                        : "offline"
                    )
                  }
                />
              </button>

              <button
                className={
                  "aw-agent-tab"
                  + (
                    activeAgent
                      === "data_digest"
                      ? " active"
                      : ""
                  )
                }
                onClick={() =>
                  setActiveAgent(
                    "data_digest",
                  )
                }
                type="button"
              >
                {tr(
                  "dataDigest",
                )}
                <span
                  className={
                    "aw-status-dot "
                    + (
                      status
                        ?.data_digest_agent
                        .configured
                        ? "online"
                        : "warning"
                    )
                  }
                />
              </button>

              <button
                type="button"
                className={`aw-agent-tab aw-library-toggle${libraryOpen ? " active" : ""}`}
                aria-expanded={libraryOpen}
                onClick={() => setLibraryOpen((open) => !open)}
              >
                {tr("reports")} ({allReports.length})
              </button>
            </div>
          </header>


          {error && (
            <div className="aw-error">
              {error}
            </div>
          )}


          <section className="aw-chat-scroll">
            {!messages.length
              && !pending
              && (
              <div className="aw-empty-chat">
                <div className="aw-empty-title">
                  {tr(
                    "startAnalysis",
                  )}
                </div>

                <p>
                  {tr(
                    "startAnalysisDescription",
                  )}
                </p>
              </div>
            )}

            {messages.map(
              (report) => {
                const q =
                  reportQuestion(
                    report,
                    tr(
                      "digestRequest",
                    ),
                  );

                const isOpen =
                  expanded.has(
                    report.id,
                  );

                const label =
                  report.report_type
                    === "decision"
                    ? tr(
                        "decisionAgent",
                      )
                    : tr(
                        "dataDigest",
                      );

                return (
                  <div
                    key={
                      report.id
                    }
                    className="aw-turn"
                  >
                    {q && (
                      <div className="aw-user-row">
                        <div className="aw-user-bubble">
                          {q}
                        </div>
                      </div>
                    )}

                    <div className="aw-assistant-row">
                      <article className="aw-report-message">
                        <header className="aw-report-message-header">
                          <div>
                            <div className="aw-eyebrow">
                              {label}
                              {" · "}
                              {report.provider}
                            </div>

                            <div className="aw-report-message-title">
                              {formatReportDisplayTitle(report, tr("digestRequest"))}
                            </div>

                            <div className="aw-meta">
                              {formatDate(
                                report.generated_at,
                                language,
                              )}
                              {" · "}
                              {report.status}
                            </div>
                          </div>

                          <div className="aw-inline-actions">
                            <button
                              className="aw-text-button"
                              onClick={() =>
                                setSelectedReport(
                                  report,
                                )
                              }
                              type="button"
                            >
                              {tr(
                                "openSeparately",
                              )}
                            </button>

                            <button
                              className="aw-text-button"
                              onClick={() =>
                                toggleExpanded(
                                  report.id,
                                )
                              }
                              type="button"
                            >
                              {isOpen
                                ? tr(
                                    "collapse",
                                  )
                                : tr(
                                    "expand",
                                  )}
                            </button>
                          </div>
                        </header>

                        {isOpen ? (
                          <>
                            <MarkdownReport
                              markdown={
                                report
                                  .content_markdown
                              }
                            />
                            <SurfaceAreaAttachments content={report.content_json} />
                            <RiverStatisticsAttachment content={report.content_json} />
                            <AgentGeoJsonAttachment content={report.content_json} title={report.title} />
                            <EvidenceTrace report={report} />
                          </>
                        ) : (
                          <div className="aw-report-summary">
                            {report.summary
                              || tr(
                                "reportReady",
                              )}
                          </div>
                        )}
                      </article>
                    </div>
                  </div>
                );
              },
            )}


            {pending && (
              <div className="aw-turn">
                <div className="aw-user-row">
                  <div className="aw-user-bubble">
                    {pending.question}
                  </div>
                </div>

                <div className="aw-assistant-row">
                  <div className="aw-thinking">
                    <span className="aw-thinking-dot" />
                    <span className="aw-thinking-dot" />
                    <span className="aw-thinking-dot" />

                    <span>
                      {pending.type
                        === "decision"
                        ? tr(
                            "decisionThinking",
                          )
                        : tr(
                            "digestThinking",
                          )}
                    </span>
                  </div>
                </div>
              </div>
            )}

            <div
              ref={
                chatBottomRef
              }
            />
          </section>


          <footer
            className="aw-composer"
            ref={composerRef}
          >
            {waterContext && activeAgent === "decision" && (
              <div className="aw-water-context" role="status">
                <span><strong>Контекст карты</strong>{waterContext.selection.label ?? waterContext.selection.id}</span>
                <small>{waterContext.basin_id ?? "Бассейн не выбран"}{waterContext.forecast ? ` · ${waterContext.forecast.model_id.toUpperCase()} · ${new Date(waterContext.forecast.valid_time).toLocaleString("ru-RU")}` : ""}</small>
                <button type="button" onClick={() => setWaterContext(null)} aria-label="Убрать контекст карты">×</button>
              </div>
            )}
            {activeAgent
              === "decision"
              ? (
                <>
                  {(!messages.length || examplesOpen) && (
                    <div
                      className="aw-prompt-examples"
                      aria-label={promptExamplesLabel}
                    >
                      <span className="aw-prompt-examples-label">
                        {promptExamplesLabel}
                      </span>
                      <div className="aw-prompt-examples-list">
                        {promptExamples.map((example) => (
                          <button
                            key={example.id}
                            type="button"
                            className="aw-prompt-example"
                            disabled={loading}
                            title={example.prompt}
                            onClick={() => {
                              setQuestion(example.prompt);
                              setExamplesOpen(false);
                            }}
                          >
                            {example.title}
                          </button>
                        ))}
                      </div>
                    </div>
                  )}

                  <textarea
                    value={
                      question
                    }
                    onChange={
                      (event) =>
                        setQuestion(
                          event
                            .target
                            .value,
                        )
                    }
                    onKeyDown={
                      handleKeyDown
                    }
                    placeholder={
                      tr(
                        "decisionPlaceholder",
                      )
                    }
                    rows={3}
                    disabled={
                      loading
                    }
                  />

                  <div className="aw-composer-footer">
                    <div className="aw-model-controls">
                      <label htmlFor="aw-decision-model">{tr("modelLabel")}</label>
                      <select
                        id="aw-decision-model"
                        value={decisionModel}
                        disabled={loading}
                        onChange={(event) => setDecisionModel(event.target.value as DecisionModel)}
                      >
                        {(status?.decision_models?.options.filter(
                          (option) => option.configured && option.available,
                        ) || [
                          { id: "ai_su_local", label: "AI-SU Local", configured: true, available: true, model: null },
                        ]).map((option) => (
                          <option
                            key={option.id}
                            value={option.id}
                          >
                            {option.label}
                          </option>
                        ))}
                      </select>
                      {messages.length > 0 && (
                        <button
                          type="button"
                          className="aw-examples-toggle"
                          aria-expanded={examplesOpen}
                          onClick={() => setExamplesOpen((open) => !open)}
                        >
                          {tr("examplesToggle")}
                        </button>
                      )}
                      <span>{tr("sendHint")}</span>
                    </div>

                    <button
                      className="aw-primary-button"
                      onClick={() =>
                        void sendDecision()
                      }
                      disabled={
                        loading
                        || question
                          .trim()
                          .length
                          < 3
                      }
                      type="button"
                    >
                      {loading
                        ? tr(
                            "analyzing",
                          )
                        : tr(
                            "send",
                          )}
                    </button>
                  </div>
                </>
              )
              : (
                <div className="aw-digest-composer">
                  <div>
                    <strong>
                      {tr(
                        "dataDigest",
                      )}
                    </strong>
                    <div className="aw-muted">
                      {tr(
                        "digestDescription",
                      )}
                    </div>
                  </div>

                  <button
                    className="aw-primary-button"
                    onClick={() =>
                      void createDigest()
                    }
                    disabled={
                      loading
                    }
                    type="button"
                  >
                    {loading
                      ? tr(
                          "digestCreating",
                        )
                      : tr(
                          "createDigest",
                        )}
                  </button>
                </div>
              )}
          </footer>
        </main>


        {libraryOpen && (
        <aside className="aw-library">
          <div className="aw-sidebar-header aw-library-header">
            <div>
              <strong>
                {tr(
                  "reports",
                )}
              </strong>
              <span className="aw-library-count">
                {formatReportsCount(visibleReports.length, normalizeUiLang(language))}
              </span>
            </div>

            <div className="aw-library-head-actions">
              <button
                className="aw-icon-button"
                onClick={() =>
                  void refreshReportLibrary()
                }
                type="button"
                disabled={reportRefreshing}
                title={
                  tr(
                    "refresh",
                  )
                }
              >
                ↻
              </button>
              <button
                className="aw-icon-button"
                onClick={() => setLibraryOpen(false)}
                type="button"
                title={tr("collapse")}
                aria-label={tr("collapse")}
              >
                ×
              </button>
            </div>
          </div>

          {reportRefreshError && <div className="aw-error" role="alert">{reportRefreshError}</div>}

          <div className="aw-library-controls">
            <input
              value={
                reportSearch
              }
              onChange={
                (event) =>
                  setReportSearch(
                    event.target.value,
                  )
              }
              placeholder={
                tr(
                  "searchReports",
                )
              }
            />

            <div className="aw-filter-tabs">
              {(
                [
                  [
                    "all",
                    tr(
                      "filterAll",
                    ),
                  ],
                  [
                    "decision",
                    tr(
                      "filterDecision",
                    ),
                  ],
                  [
                    "data_digest",
                    tr(
                      "filterData",
                    ),
                  ],
                  ["ingestion", tr("ingestion")],
                ] as [
                  ReportFilter,
                  string,
                ][]
              ).map(
                ([
                  key,
                  label,
                ]) => (
                  <button
                    key={key}
                    className={
                      reportFilter
                        === key
                        ? "active"
                        : ""
                    }
                    onClick={() =>
                      setReportFilter(
                        key,
                      )
                    }
                    type="button"
                  >
                    {label}
                  </button>
                ),
              )}
            </div>

            <label className="aw-hide-errors-toggle">
              <input
                type="checkbox"
                checked={hideReportErrors}
                onChange={(e) => setHideReportErrors(e.target.checked)}
              />
              <span>{tr("hideErrors")}</span>
            </label>
          </div>

          <div className="aw-report-list">
            {visibleReports.map(
              (report) => {
                const failed = isReportError(report);
                const cleanTitle = formatReportDisplayTitle(report, tr("digestRequest"));
                const cleanSummary = formatReportDisplaySummary(report, tr("noSummary"));
                return (
                <button
                  key={
                    report.id
                  }
                  className={`aw-report-list-item${failed ? " is-error" : ""}`}
                  onClick={() =>
                    setSelectedReport(
                      report,
                    )
                  }
                  type="button"
                >
                  <span className="aw-report-list-top">
                    <span className="aw-report-badges">
                      <span className="aw-report-kind">
                        {report.report_type
                          === "decision"
                          ? tr(
                              "decisionShort",
                            )
                          : report.report_type === "ingestion"
                          ? tr("ingestion")
                          : tr(
                              "digestShort",
                            )}
                      </span>
                      {failed && <span className="aw-report-status-err">{tr("errorBadge")}</span>}
                    </span>

                    <span className="aw-report-list-right">
                      <span className="aw-report-list-date">
                        {formatDate(
                          report.generated_at,
                          language,
                        )}
                      </span>
                      <span
                        className="aw-report-delete-icon"
                        role="button"
                        tabIndex={0}
                        title={tr("delete")}
                        aria-label={tr("deleteReport")}
                        onClick={
                          (event) => {
                            event.stopPropagation();
                            void removeReport(report);
                          }
                        }
                        onKeyDown={
                          (event) => {
                            if (event.key === "Enter" || event.key === " ") {
                              event.preventDefault();
                              event.stopPropagation();
                              void removeReport(report);
                            }
                          }
                        }
                      >
                        ×
                      </span>
                    </span>
                  </span>

                  <span className="aw-report-list-title" title={cleanTitle}>
                    {cleanTitle}
                  </span>

                  <span className="aw-report-list-summary">
                    {cleanSummary}
                  </span>
                </button>
                );
              },
            )}

            {!visibleReports.length && (
              <div className="aw-empty-library">
                {tr(
                  "nothingFound",
                )}
              </div>
            )}
          </div>
        </aside>
        )}
      </div>


      {selectedReport && (
        <ReportDrawer
          report={
            selectedReport
          }
          threads={
            threads
          }
          onClose={() =>
            setSelectedReport(
              null,
            )
          }
          onDelete={
            removeReport
          }
          onGoToThread={
            goToReportThread
          }
          onOpenLibrary={(id) => navigate(`/reports?report=${id}`)}
        />
      )}
    </div>
  );
}
