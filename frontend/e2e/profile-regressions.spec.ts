import { expect, test } from "@playwright/test";

const original = {
  id: 41,
  email: "qa@example.test",
  full_name: "Original Analyst",
  organization: "Water Lab",
  position: "Analyst",
  phone: "+7 700 000 00 00",
  role: "analyst",
  is_active: true,
};

async function prepareProfile(page: import("@playwright/test").Page, credentialsStatus = 200) {
  await page.route("**/api/**", async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    if (!path.startsWith("/api/")) return route.continue();
    if (path === "/api/auth/me") return route.fulfill({ json: { ...original, created_at: "2026-01-01T00:00:00Z" } });
    if (path === "/api/profile" && request.method() === "GET") return route.fulfill({ json: original });
    if (path === "/api/profile" && request.method() === "PATCH") {
      const body = request.postDataJSON();
      return route.fulfill({ json: { ...original, ...body } });
    }
    if (path === "/api/credentials" && request.method() === "GET") {
      if (credentialsStatus !== 200) return route.fulfill({ status: credentialsStatus, json: { detail: "Credential service unavailable" } });
      return route.fulfill({ json: [] });
    }
    if (path === "/api/auth/change-password" && request.method() === "POST") return route.fulfill({ json: { ok: true } });
    if (path === "/api/credentials" && request.method() === "POST") return route.fulfill({ json: { id: 9, name: "QA token", provider: "anthropic", masked_value: "••••" } });
    return route.fulfill({ json: {} });
  });
  await page.addInitScript(() => {
    localStorage.setItem("i18nextLng", "en");
    localStorage.setItem("language", "en");
  });
  await page.goto("/profile");
  await expect(page.getByRole("heading", { name: /profile/i })).toBeVisible({ timeout: 10_000 });
}

test("profile draft survives locale changes and cancel restores the saved value", async ({ page }) => {
  await prepareProfile(page);
  await page.getByRole("button", { name: /edit profile/i }).click();
  const nameInput = page.getByLabel(/full name/i);
  await nameInput.fill("Unsaved Draft");
  await page.getByRole("button", { name: "RU", exact: true }).click();
  await expect(page.getByLabel(/полное имя/i)).toHaveValue("Unsaved Draft");
  await page.getByRole("button", { name: /cancel|отмена/i }).first().click();
  await expect(page.getByRole("heading", { name: "Original Analyst" })).toBeVisible();
});

test("profile stays usable when credentials service fails and credential retry recovers", async ({ page }) => {
  let credentialCalls = 0;
  await page.route("**/api/**", async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    if (!path.startsWith("/api/")) return route.continue();
    if (path === "/api/auth/me") return route.fulfill({ json: { ...original, created_at: "2026-01-01T00:00:00Z" } });
    if (path === "/api/profile" && request.method() === "GET") return route.fulfill({ json: original });
    if (path === "/api/credentials" && request.method() === "GET") {
      credentialCalls += 1;
      return credentialCalls === 1
        ? route.fulfill({ status: 503, json: { detail: "Credential service unavailable" } })
        : route.fulfill({ json: [] });
    }
    return route.fulfill({ json: {} });
  });
  await page.addInitScript(() => { localStorage.setItem("i18nextLng", "en"); localStorage.setItem("language", "en"); });
  await page.goto("/profile");
  await expect(page.getByRole("heading", { name: "Original Analyst" })).toBeVisible({ timeout: 10_000 });
  await expect(page.getByRole("alert").getByRole("button", { name: /try again/i })).toBeVisible();
  await page.getByRole("alert").getByRole("button", { name: /try again/i }).click();
  await expect(page.getByText("No API keys configured.")).toBeVisible();
});

test("password form validates confirmation and reports successful save using fixture API", async ({ page }) => {
  let passwordSubmissions = 0;
  await prepareProfile(page);
  await page.route("**/api/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (!path.startsWith("/api/")) return route.continue();
    if (path === "/api/auth/change-password") { passwordSubmissions += 1; return route.fulfill({ json: { ok: true } }); }
    return route.fallback();
  });
  await page.getByRole("button", { name: /change password/i }).click();
  await page.getByLabel(/current password/i).fill("fixture-current");
  await page.getByLabel(/^new password/i).fill("fixture-next-123");
  await page.getByLabel(/confirm new password/i).fill("fixture-other-123");
  await page.getByRole("button", { name: /save password/i }).click();
  expect(passwordSubmissions).toBe(0);
  await expect(page.getByRole("alert")).toBeVisible();
  await page.getByLabel(/confirm new password/i).fill("fixture-next-123");
  await page.getByRole("button", { name: /save password/i }).click();
  await expect(page.getByRole("status").filter({ hasText: /updated|changed|success/i })).toBeVisible();
  expect(passwordSubmissions).toBe(1);
});
