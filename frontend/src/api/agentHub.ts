import type { WaterAgentContext } from "../features/map/agentContext";
import { cachedRequest, invalidateCache } from "../utils/clientCache";

const API_URL =
  (import.meta.env.VITE_API_URL as string | undefined)?.trim() || "";

async function request<T>(
  path: string,
  init: RequestInit = {},
): Promise<T> {
  const headers =
    new Headers(init.headers || {});

  headers.set(
    "Content-Type",
    "application/json",
  );

  const response = await fetch(
    `${API_URL}${path}`,
    {
      ...init,
      headers,
      credentials: "include",
    },
  );

  if (response.status === 401) {
    window.location.href = "/login";
  }

  if (!response.ok) {
    let message =
      `HTTP ${response.status}`;

    try {
      const body =
        await response.json();

      if (
        typeof body?.detail === "string"
      ) {
        message = body.detail;
      }
    } catch {
      // no-op
    }

    throw new Error(message);
  }

  return response.json() as Promise<T>;
}

export interface AgentThread {
  id: number;
  title: string;
  created_by_user_id: number | null;
  created_at: string;
  updated_at: string;
  deleted_at: string | null;
  report_count: number;
  last_report_at: string | null;
}

export interface AgentReport {
  id: number;
  report_type:
    | "decision"
    | "data_digest"
    | "ingestion";
  thread_id: number | null;
  title: string;
  summary: string | null;
  content_markdown: string;
  content_json: Record<
    string,
    unknown
  >;
  generated_at: string;
  agent_name: string;
  provider: string;
  model: string | null;
  trigger_type: string;
  status: string;
  metrics_json: Record<
    string,
    unknown
  >;
  source_refs_json: unknown[];
  created_by_user_id: number | null;
  error: string | null;
  deleted_at: string | null;
}

export interface AgentStatus {
  decision_agent: {
    provider: string;
    configured: boolean;
    model: string | null;
    sdk_version?: string | null;
  };
  data_digest_agent: {
    provider: string;
    configured: boolean;
    model: string | null;
    sdk_version?: string | null;
  };
  decision_models: {
    default: "claude";
    options: Array<{
      id: "claude" | "ai_su_local";
      label: string;
      configured: boolean;
      available: boolean;
      model: string | null;
      contract_version?: string;
    }>;
  };
}

export interface AutomationSchedule {
  id: number;
  enabled: boolean;
  frequency:
    | "daily"
    | "every_n_days"
    | "weekly"
    | "biweekly"
    | "monthly";
  interval_value: number;
  weekday: number;
  run_time: string;
  timezone: string;
  parser_mode:
    | "changed_only"
    | "full";
  last_started_at: string | null;
  last_success_at: string | null;
  last_failed_at: string | null;
  next_run_at: string | null;
  updated_at: string;
}

export interface AutomationRun {
  id: number;
  trigger_type: string;
  status: string;
  command: string | null;
  started_at: string;
  finished_at: string | null;
  returncode: number | null;
  report_id: number | null;
  error: string | null;
}

export const agentHubApi = {
  status: () =>
    cachedRequest("agentHub:status", 60_000, () =>
      request<AgentStatus>("/api/agent-hub/status"),
    ),

  threads: () =>
    cachedRequest("agentHub:threads", 30_000, () =>
      request<AgentThread[]>("/api/agent-hub/threads?limit=200"),
    ),

  createThread: (
    title = "Новый чат",
  ) => {
    invalidateCache("agentHub:");
    return request<AgentThread>(
      "/api/agent-hub/threads",
      {
        method: "POST",
        body: JSON.stringify({
          title,
        }),
      },
    );
  },

  renameThread: (
    threadId: number,
    title: string,
  ) => {
    invalidateCache("agentHub:");
    return request<AgentThread>(
      `/api/agent-hub/threads/${threadId}`,
      {
        method: "PATCH",
        body: JSON.stringify({
          title,
        }),
      },
    );
  },

  deleteThread: (
    threadId: number,
  ) => {
    invalidateCache("agentHub:");
    return request<{
      ok: boolean;
      thread_id: number;
      reports_preserved: boolean;
    }>(
      `/api/agent-hub/threads/${threadId}`,
      {
        method: "DELETE",
      },
    );
  },

  threadReports: (
    threadId: number,
  ) =>
    request<AgentReport[]>(
      `/api/agent-hub/threads/${threadId}/reports?limit=500`,
    ),

  reports: (
    reportType?: string,
  ) =>
    cachedRequest(`agentHub:reports:${reportType || "all"}`, 30_000, () =>
      request<AgentReport[]>(
        `/api/agent-hub/reports?limit=500${
          reportType
            ? `&report_type=${encodeURIComponent(
                reportType,
              )}`
            : ""
        }`,
      ),
    ),

  report: (
    reportId: number,
  ) =>
    request<AgentReport>(
      `/api/agent-hub/reports/${reportId}`,
    ),

  deleteReport: (
    reportId: number,
  ) => {
    invalidateCache("agentHub:");
    return request<{
      ok: boolean;
      report_id: number;
    }>(
      `/api/agent-hub/reports/${reportId}`,
      {
        method: "DELETE",
      },
    );
  },

  decision: (
    question: string,
    threadId?: number | null,
    title?: string,
    modelProvider: "claude" | "ai_su_local" = "claude",
    waterContext?: WaterAgentContext | null,
  ) => {
    invalidateCache("agentHub:");
    return request<AgentReport>(
      "/api/agent-hub/decision",
      {
        method: "POST",
        body: JSON.stringify({
          question,
          title: title || null,
          thread_id:
            threadId || null,
          model_provider:
            modelProvider,
          water_context: waterContext || null,
        }),
      },
    );
  },

  digest: (
    threadId?: number | null,
  ) => {
    invalidateCache("agentHub:");
    return request<AgentReport>(
      "/api/agent-hub/digest",
      {
        method: "POST",
        body: JSON.stringify({
          thread_id:
            threadId || null,
        }),
      },
    );
  },

  schedule: () =>
    request<AutomationSchedule>(
      "/api/agent-hub/schedule",
    ),

  updateSchedule: (
    data: Partial<AutomationSchedule>,
  ) =>
    request<AutomationSchedule>(
      "/api/agent-hub/schedule",
      {
        method: "PATCH",
        body: JSON.stringify(data),
      },
    ),

  runNow: () =>
    request<{
      status: string;
      message: string;
    }>(
      "/api/agent-hub/schedule/run-now",
      {
        method: "POST",
        body: JSON.stringify({}),
      },
    ),

  runs: () =>
    request<AutomationRun[]>(
      "/api/agent-hub/runs",
    ),

  snapshot: () => request<{snapshot_id: string | null; created_at: string | null; stores: Record<string, unknown>}>(
    "/api/data/snapshot", { cache: "no-store" },
  ),

  ingestionStatus: () => request<{status: string; run_id: number | null}>(
    "/api/agent-hub/ingestion-status", { cache: "no-store" },
  ),
};
