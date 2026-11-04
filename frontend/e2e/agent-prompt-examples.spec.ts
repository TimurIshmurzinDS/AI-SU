import { expect, test } from "@playwright/test";

test("decision prompt examples are localized, keyboard accessible, and never auto-submit", async ({ page }) => {
  let decisionRequests = 0;
  const pageErrors: string[] = [];
  page.on("pageerror", (error) => pageErrors.push(error.message));

  await page.route("**/api/**", async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    if (!path.startsWith("/api/")) {
      return route.continue();
    }
    if (request.method() === "POST" && path.includes("/decision")) {
      decisionRequests += 1;
    }
    if (path === "/api/auth/me") {
      return route.fulfill({
        json: { id: 1, role: "analyst", email: "test@example.org", full_name: "Test", is_active: true },
      });
    }
    if (path === "/api/agent-hub/status") {
      return route.fulfill({
        json: {
          decision_agent: { configured: true },
          data_digest_agent: { configured: true },
          decision_models: {
            default: "ai_su_local",
            options: [{ id: "ai_su_local", configured: true, available: true, label: "AI-SU Local" }],
          },
        },
      });
    }
    if (path === "/api/agent-hub/threads" && request.method() === "POST") {
      return route.fulfill({
        json: {
          id: 1,
          title: "New chat",
          created_by_user_id: 1,
          created_at: "2026-10-22T00:00:00Z",
          updated_at: "2026-10-22T00:00:00Z",
          deleted_at: null,
          report_count: 0,
          last_report_at: null,
        },
      });
    }
    if (path === "/api/agent-hub/threads") {
      return route.fulfill({ json: [] });
    }
    return route.fulfill({ json: [] });
  });

  const locales = [
    { code: "ru", label: "Примеры аналитических запросов", button: "Площадь Балхаша за 3 года", content: "одинаковые месяцы" },
    { code: "kk", label: "Аналитикалық сұрау үлгілері", button: "Балқаш ауданының 3 жылдық серпіні", content: "айларды салыстыр" },
    { code: "en", label: "Analysis prompt examples", button: "Three-year Balkhash area trend", content: "same months" },
  ];

  for (const locale of locales) {
    await page.goto("/agents");
    await page.evaluate((code) => {
      localStorage.setItem("i18nextLng", code);
      localStorage.setItem("language", code);
    }, locale.code);
    await page.reload();

    const examples = page.getByLabel(locale.label);
    await expect(examples).toBeVisible();
    await expect(examples.getByRole("button")).toHaveCount(5);

    const example = examples.getByRole("button", { name: locale.button });
    await example.focus();
    await expect(example).toBeFocused();
    await example.press("Enter");
    await expect(page.locator(".aw-composer textarea")).toContainText(locale.content);
    expect(decisionRequests).toBe(0);
  }

  expect(pageErrors).toEqual([]);
});
