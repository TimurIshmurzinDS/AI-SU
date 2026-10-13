const DEFAULT_API_URL = "http://localhost:8000";
const API_URL =
  (import.meta.env.VITE_API_URL as string | undefined)?.trim() ||
  (import.meta.env.PROD ? "" : DEFAULT_API_URL);

interface ForgotPasswordResponse {
  message: string;
  development_reset_url: string | null;
}

interface ResetPasswordResponse {
  message: string;
}

async function publicApiRequest<T>(
  path: string,
  body: Record<string, string>
): Promise<T> {
  const response = await fetch(`${API_URL}${path}`, {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });

  if (!response.ok) {
    let message = `HTTP ${response.status}`;
    try {
      const payload = await response.json();
      if (typeof payload?.detail === "string") {
        message = payload.detail;
      }
    } catch {
      // Keep the HTTP status when the response has no JSON body.
    }
    throw new Error(message);
  }

  return response.json() as Promise<T>;
}

export function forgotPassword(email: string): Promise<ForgotPasswordResponse> {
  return publicApiRequest("/api/auth/forgot-password", { email });
}

export function resetPassword(
  token: string,
  newPassword: string
): Promise<ResetPasswordResponse> {
  return publicApiRequest("/api/auth/reset-password", {
    token,
    new_password: newPassword,
  });
}
