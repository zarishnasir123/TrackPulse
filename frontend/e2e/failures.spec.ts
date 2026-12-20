import { expect, test } from "@playwright/test";

import { openAs, PASSWORD, PEOPLE, PLACES, signIn, signOut, withoutPublicServices } from "./support/world";

test("a wrong password says so and keeps the address", async ({ page }) => {
    await page.goto("/customer/orders");
    await expect(page).toHaveURL(/login/);
    await page.getByLabel("Email").fill(`${PEOPLE.customerA}@example.com`);
    await page.getByLabel("Password", { exact: true }).fill(`${PASSWORD}-wrong`);
    await page.getByRole("button", { name: "Sign in" }).click();
    await expect(page.getByRole("alert")).toContainText("Invalid email or password");
    await expect(page.getByLabel("Email")).toHaveValue(`${PEOPLE.customerA}@example.com`);

    await signIn(page, "customerA");
    // The page that was asked for before signing in.
    await expect(page).toHaveURL(/\/customer\/orders/);
});

test("an expired access token is renewed once, without the user noticing", async ({ context, page }) => {
    await withoutPublicServices(context);
    await page.goto("/login");
    await expect(page.getByLabel("Email")).toBeVisible();
    let renewals = 0;
    page.on("request", (request) => {
        renewals += request.url().endsWith("/api/auth/refresh/") ? 1 : 0;
    });
    const refused = new Set<string>();
    await page.route("**/api/orders/**", (route) => {
        // All requests of the overview meet an expired token at the same time, as after a night with an open page.
        const first = !refused.has(route.request().url());
        refused.add(route.request().url());
        return first ? route.fulfill({ status: 401, json: { error: { code: "authentication_required", message: "Expired" } } }) : route.continue();
    });
    await signIn(page, "customerA");
    await expect(page.getByRole("row", { name: /Open order/ }).first()).toBeVisible();
    await expect(page.locator('[data-metric="Delivered"] [data-value]')).toHaveText(/\d+/);
    expect(refused.size).toBeGreaterThanOrEqual(3);
    // The server ends the session if one refresh token is used twice.
    expect(renewals).toBe(1);
});

test("a session that is ended on another device stops this one", async ({ browser }) => {
    const here = await openAs(browser, "customerB");
    const there = await openAs(browser, "customerB", { userAgent: "Mozilla/5.0 (X11; Linux x86_64; rv:140.0) Gecko/20100101 Firefox/140.0" });
    await here.goto("/profile");
    await here.getByRole("listitem").filter({ hasText: "Firefox on Linux" }).first().getByRole("button", { name: "Sign out" }).click();
    await expect(here.getByText("The device is signed out")).toBeVisible();
    // The live connection notices it, even if nobody touches the page.
    await expect(there).toHaveURL(/login/, { timeout: 40_000 });
    await expect(there.getByText("Your session has ended")).toBeVisible();

    const secondTab = await here.context().newPage();
    await secondTab.goto("/customer");
    await expect(secondTab.getByText("Recent orders")).toBeVisible();
    await signOut(here);
    await expect(secondTab).toHaveURL(/login/);
    await here.goBack();
    await expect(here).toHaveURL(/login/);
    await Promise.all([here.context().close(), there.context().close()]);
});

test("a map without streets and a missing route do not stop an order", async ({ browser }) => {
    const page = await openAs(browser, "customerA");
    await page.context().route("https://tiles.openfreemap.org/**", (route) => route.abort());
    await page.route("**/api/routes/preview/", (route) => route.fulfill({ status: 503, json: { error: { code: "road_graph_unavailable", message: "The prepared road network is unavailable." } } }));
    await page.goto("/customer/new");
    await expect(page.getByText("The streets can't be loaded")).toBeVisible();
    for (const [field, place] of [["Pickup", PLACES.civilLines], ["Drop-off", PLACES.kashmirRoad]] as const) {
        await page.getByRole("combobox", { name: field }).fill(place.name);
        await page.getByRole("option", { name: new RegExp(place.name) }).click();
    }
    await expect(page.getByRole("img", { name: /^Pickup/ })).toBeVisible();
    await expect(page.getByText("The distance can't be calculated right now")).toBeVisible({ timeout: 30_000 });
    await expect(page.getByRole("button", { name: "Place order" })).toBeEnabled();
    await page.context().close();
});

test("a lost network is shown and repaired", async ({ browser }) => {
    const page = await openAs(browser, "dispatcher");
    const header = page.getByRole("banner").getByRole("status");
    await expect(header).toHaveText("Live");
    await page.context().setOffline(true);
    await expect(header).toHaveText("Reconnecting", { timeout: 60_000 });
    await page.context().setOffline(false);
    await expect(header).toHaveText("Live", { timeout: 40_000 });
    await page.context().close();
});

test("GPS needs the permission of the rider, and then reports the real position", async ({ browser }) => {
    const page = await openAs(browser, "riderB", { geolocation: { latitude: 32.17, longitude: 74.19, accuracy: 12 }, permissions: [] });
    await page.goto("/rider");
    const online = page.getByRole("button", { name: /^(Go online|Report my position)$/ });
    await online.click();
    await expect(page.getByText("Location is blocked")).toBeVisible();
    await page.context().grantPermissions(["geolocation"]);
    await online.click();
    await expect(page.getByText("Real GPS")).toBeVisible();
    await expect(page.getByText("Position is live")).toBeVisible();
    await page.getByRole("button", { name: "Go offline" }).click();
    await expect(page.getByText("You are offline")).toBeVisible();
    await page.context().close();
});

test("an escalated job starts again only with a reason", async ({ browser }) => {
    const page = await openAs(browser, "dispatcher");
    await page.goto("/dispatch/jobs?status=ESCALATED");
    await page.getByRole("row", { name: /Open dispatch job/ }).last().click();
    await page.getByRole("button", { name: "Search again" }).click();
    const dialog = page.getByRole("alertdialog");
    await dialog.getByRole("button", { name: "Start the search" }).click();
    await expect(dialog.getByText("Write down a reason first.")).toBeVisible();
    await dialog.getByLabel(/Why do you start it again/).fill("Riders have come online");
    await dialog.getByRole("button", { name: "Start the search" }).click();
    await expect(page.getByText(/has started again/)).toBeVisible();
    await expect(page.getByText("“Riders have come online”")).toBeVisible();
    await page.context().close();
});
