import { expect, test } from "@playwright/test";

import { withoutPublicServices } from "./support/world";

test("a new customer creates an account and then signs in on the login page", async ({ context, page }) => {
    await withoutPublicServices(context);
    // A new name for every run. The backend allows five registrations per five minutes and address.
    const name = `e2e_${Date.now().toString(36)}`;
    const password = "Lahore-parcels-2026";
    let sessions = 0;
    page.on("request", (request) => {
        sessions += request.url().endsWith("/api/auth/login/") ? 1 : 0;
    });

    await page.goto("/register");
    await page.getByLabel("Username").fill(name);
    await page.getByLabel("Email").fill(`${name}@example.com`);
    await page.getByLabel("Password", { exact: true }).fill(password);
    await page.getByLabel("Repeat the password").fill(password);
    await page.getByRole("button", { name: "Create account" }).click();

    await expect(page).toHaveURL(/\/login$/);
    await expect(page.getByText("Your account is ready")).toBeVisible();
    await expect(page.getByLabel("Email")).toHaveValue(`${name}@example.com`);
    await expect(page.getByLabel("Password", { exact: true })).toBeFocused();
    expect(sessions).toBe(0);
    // Without signing in, a reload must not open the app.
    await page.reload();
    await expect(page).toHaveURL(/\/login$/);

    await page.getByLabel("Password", { exact: true }).fill(password);
    await page.getByRole("button", { name: "Sign in" }).click();
    await expect(page).toHaveURL(/\/customer$/);
    await expect(page.getByRole("heading", { name: "Overview" })).toBeVisible();
});
