import { expect, test } from "@playwright/test";

test.use({ colorScheme: "dark" });

test("first visit is light, saved preference survives, and the redundant lock card is absent", async ({ page }) => {
  await page.route("**/api/auth/me", (route) => route.fulfill({ status: 401, json: { detail: "Unauthorized" } }));

  await page.goto("/login");
  await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
  await expect(page.locator(".login-form-icon")).toHaveCount(0);

  await page.evaluate(() => localStorage.setItem("theme", "dark"));
  await page.reload();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
});
