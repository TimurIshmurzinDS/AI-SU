const CONFIGURED_API_URL =
  (import.meta.env.VITE_API_URL as string | undefined)?.trim();

// Empty means same-origin; Vite proxies /api in development and production
// serves the frontend and API behind the same public origin.
const RESOLVED_API_URL = CONFIGURED_API_URL || "";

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
  provider: "anthropic";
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

export interface SatelliteProviderStatusData {
  configured: boolean;
  enabled: boolean;
  state: "DISABLED" | "CONFIGURED" | "STAC_REACHABLE" | "ASSET_ACCESS_READY" | "ERROR";
  provider: string;
  credentials_configured: boolean;
  stac_reachable: boolean;
  asset_access_ready: boolean;
  raster_backend: string;
  asset_access_issue?: boolean;
  last_probe?: {
    checked_at: string;
    stage: string | null;
    error_code: string | null;
  } | null;
}

async function apiRequest<T>(
  path: string,
  options: RequestInit = {}
): Promise<T> {
  const response = await fetch(`${RESOLVED_API_URL}${path}`, {
    ...options,
    credentials: "include",

    headers: {
      "Content-Type": "application/json",
      ...(options.headers || {}),
    },
  });

  if (response.status === 401) {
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

export function getLlmHealth(): Promise<{provider: string; model: string | null;
  credential_source: string; credential_present: boolean; status: string;
  model_available?: boolean | null}> {
  return apiRequest("/api/llm/health", { cache: "no-store" });
}

export function getLlmCatalog(
  provider: string,
  credentialId: number | null
): Promise<LlmCatalog> {
  const query = new URLSearchParams({ provider });
  if (credentialId !== null) query.set("credential_id", String(credentialId));
  return apiRequest<LlmCatalog>(`/api/llm/catalog?${query.toString()}`);
}

export function getSatelliteProviderStatus(): Promise<{
  provider: SatelliteProviderStatusData;
  dynamic_qgis_publication: boolean;
}> {
  return apiRequest("/api/eo/status", { cache: "no-store" });
}

export function updateLlmPreference(data: {
  provider: "anthropic";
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

