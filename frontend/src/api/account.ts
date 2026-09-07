const API_URL = "http://localhost:8000";

const CONFIGURED_API_URL =
  (import.meta.env.VITE_API_URL as string | undefined)?.trim();

// Keep the local default while allowing deployments to configure the API.
// eslint-disable-next-line @typescript-eslint/no-unused-vars
const RESOLVED_API_URL = CONFIGURED_API_URL || API_URL;

export interface ProfileData {
  id: number;
  email: string;
  full_name: string | null;
  role: string;
  is_active: boolean;
  organization: string | null;
  position: string | null;
  phone: string | null;
}

export interface ProfileUpdate {
  full_name?: string | null;
  organization?: string | null;
  position?: string | null;
  phone?: string | null;
}

export interface UserSettings {
  language: "ru" | "kk" | "en";
  theme: "light" | "dark";
  critical_alerts: boolean;
  ai_agent_events: boolean;
}

export interface Credential {
  id: number;
  provider: string;
  name: string;
  masked_value: string;
  created_at: string;
  updated_at: string;
}

export interface CredentialCreate {
  provider: string;
  name: string;
  secret: string;
}

export interface LlmPreference {
  id: number;
  user_id: number;
  provider: "anthropic" | "openai" | "ollama";
  model: string;
  credential_id: number | null;
  created_at: string;
  updated_at: string;
}

export interface LlmCatalog {
  provider: string;
  credential_id: number | null;
  models: Array<{ id: string; provider: string }>;
  error: string | null;
}

export interface Integration {
  id: number;
  provider: string;
  status: string;
  external_account_id: string | null;
  created_at: string;
  updated_at: string;
}

function getToken(): string {
  const token = localStorage.getItem("access_token");

  if (!token) {
    throw new Error("Authentication token not found");
  }

  return token;
}

async function apiRequest<T>(
  path: string,
  options: RequestInit = {}
): Promise<T> {
  const token = getToken();

  const response = await fetch(`${RESOLVED_API_URL}${path}`, {
    ...options,

    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
      ...(options.headers || {}),
    },
  });

  if (response.status === 401) {
    localStorage.removeItem("access_token");

    window.location.href = "/login";

    throw new Error("Session expired");
  }

  if (!response.ok) {
    let message = `HTTP ${response.status}`;

    try {
      const body = await response.json();

      if (typeof body?.detail === "string") {
        message = body.detail;
      }
    } catch {
      // Ignore JSON parsing errors.
    }

    throw new Error(message);
  }

  if (response.status === 204) {
    return undefined as T;
  }

  return response.json() as Promise<T>;
}


/* ============================================================
   PROFILE
   ============================================================ */

export function getProfile(): Promise<ProfileData> {
  return apiRequest<ProfileData>(
    "/api/profile"
  );
}

export function updateProfile(
  data: ProfileUpdate
): Promise<ProfileData> {
  return apiRequest<ProfileData>(
    "/api/profile",
    {
      method: "PATCH",
      body: JSON.stringify(data),
    }
  );
}


/* ============================================================
   SETTINGS
   ============================================================ */

export function getSettings(): Promise<UserSettings> {
  return apiRequest<UserSettings>(
    "/api/settings"
  );
}

export function updateSettings(
  data: Partial<UserSettings>
): Promise<UserSettings> {
  return apiRequest<UserSettings>(
    "/api/settings",
    {
      method: "PATCH",
      body: JSON.stringify(data),
    }
  );
}

export function changePassword(current_password: string, new_password: string): Promise<void> {
  return apiRequest<void>("/api/auth/change-password", {
    method: "POST",
    body: JSON.stringify({ current_password, new_password }),
  });
}

export function getLlmPreference(): Promise<LlmPreference | null> {
  return apiRequest<LlmPreference | null>("/api/llm/preference");
}

export function getLlmCatalog(
  provider: string,
  credentialId: number | null
): Promise<LlmCatalog> {
  const query = new URLSearchParams({ provider });
  if (credentialId !== null) query.set("credential_id", String(credentialId));
  return apiRequest<LlmCatalog>(`/api/llm/catalog?${query.toString()}`);
}

export function updateLlmPreference(data: {
  provider: "anthropic" | "openai" | "ollama";
  model: string;
  credential_id: number | null;
}): Promise<LlmPreference> {
  return apiRequest<LlmPreference>("/api/llm/preference", {
    method: "PUT",
    body: JSON.stringify(data),
  });
}


/* ============================================================
   CREDENTIALS
   ============================================================ */

export function getCredentials(): Promise<Credential[]> {
  return apiRequest<Credential[]>(
    "/api/credentials"
  );
}

export function createCredential(
  data: CredentialCreate
): Promise<Credential> {
  return apiRequest<Credential>(
    "/api/credentials",
    {
      method: "POST",
      body: JSON.stringify(data),
    }
  );
}

export function deleteCredential(
  credentialId: number
): Promise<void> {
  return apiRequest<void>(
    `/api/credentials/${credentialId}`,
    {
      method: "DELETE",
    }
  );
}


/* ============================================================
   INTEGRATIONS
   ============================================================ */

export function getIntegrations(): Promise<Integration[]> {
  return apiRequest<Integration[]>(
    "/api/integrations"
  );
}

export function initializeEOtinish(): Promise<Integration> {
  return apiRequest<Integration>(
    "/api/integrations/e-otinish/initialize",
    {
      method: "POST",
    }
  );
}
