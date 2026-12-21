import { type Browser, type BrowserContext, type BrowserContextOptions, expect, type Page } from "@playwright/test";

/** The five profiles of the test scenario. `seed_demo_data --password` lets them sign in. */
export const PEOPLE = {
    customerA: "demo_ayesha",
    customerB: "demo_bilal",
    riderA: "demo_rider_adeel",
    riderB: "demo_rider_farhan",
    dispatcher: "demo_dispatcher",
} as const;

export type Person = keyof typeof PEOPLE;

export const PASSWORD = process.env.E2E_PASSWORD ?? "";

/** Two short ways in Gujranwala that are far enough apart to belong to different riders. */
export const PLACES = {
    civilLines: { name: "Civil Lines", lat: 32.1742, lng: 74.19171 },
    civilLinesSouth: { name: "Hospital Road", lat: 32.16878, lng: 74.19211 },
    peoplesColony: { name: "Peoples Colony", lat: 32.13761, lng: 74.209 },
    kashmirRoad: { name: "Kashmir Road", lat: 32.14597, lng: 74.20575 },
} as const;

type Place = (typeof PLACES)[keyof typeof PLACES];

const PLAIN_STYLE = {
    version: 8, sources: {}, layers: [{ id: "background", type: "background", paint: { "background-color": "#e9edf3" } }],
};
const STREETS = { tilejson: "3.0.0", tiles: ["https://tiles.openfreemap.org/planet/{z}/{x}/{y}.pbf"], minzoom: 0, maxzoom: 14 };
const SATELLITE_STYLE = {
    version: 8, sources: { imagery: { type: "raster", tiles: ["https://tiles.stadiamaps.com/data/imagery/{z}/{x}/{y}.png"], tileSize: 512, maxzoom: 18 } },
    layers: [{ id: "imagery", type: "raster", source: "imagery" }],
};
/** A picture of one pixel. The map stretches it over the whole tile. */
const PIXEL = Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==", "base64");

/**
 * Answer the three public services ourselves. The tests then do not depend on them, and they do not
 * use up what these projects give away for free.
 */
export async function withoutPublicServices(context: BrowserContext) {
    await context.route("https://tiles.openfreemap.org/**", (route) => {
        const { pathname } = new URL(route.request().url());
        // Tiles and fonts without any content are valid, so the maps stay plain and nothing fails.
        return route.fulfill(pathname.startsWith("/styles/") ? { json: PLAIN_STYLE } : pathname === "/planet" ? { json: STREETS } : { body: "" });
    });
    await context.route("https://tiles.stadiamaps.com/**", (route) =>
        route.fulfill(route.request().url().includes("/styles/") ? { json: SATELLITE_STYLE } : { body: PIXEL, contentType: "image/png" }));
    await context.route("https://photon.komoot.io/**", (route) => {
        const url = new URL(route.request().url());
        const found = Object.values(PLACES).filter((place) => url.pathname === "/reverse" || place.name.toLowerCase().startsWith((url.searchParams.get("q") ?? "").toLowerCase()));
        return route.fulfill({ json: { features: found.slice(0, 1).map(({ name, lat, lng }, index) => ({
            geometry: { coordinates: [lng, lat] }, properties: { osm_type: "N", osm_id: index + 1, name, city: "Gujranwala" },
        })) } });
    });
}

export async function openAs(browser: Browser, person: Person, options: BrowserContextOptions = {}): Promise<Page> {
    expect(PASSWORD, "Set E2E_PASSWORD to the password of the demo accounts").not.toBe("");
    const context = await browser.newContext({ viewport: { width: 1200, height: 800 }, reducedMotion: "no-preference", ...options });
    await withoutPublicServices(context);
    const page = await context.newPage();
    await page.goto("/login");
    await signIn(page, person);
    return page;
}

export async function signIn(page: Page, person: Person) {
    await page.getByLabel("Email").fill(`${PEOPLE[person]}@example.com`);
    await page.getByLabel("Password", { exact: true }).fill(PASSWORD);
    await page.getByRole("button", { name: "Sign in" }).click();
    await expect(page).not.toHaveURL(/login/);
}

export async function signOut(page: Page) {
    await page.getByRole("button", { name: /account of/ }).click();
    await page.getByRole("menuitem", { name: "Sign out" }).click();
    await expect(page).toHaveURL(/login/);
}

/** Find the open stop of the order form by its address and confirm it. This way needs neither GPS nor the map. */
export async function choosePlace(page: Page, stop: "pickup" | "drop-off", place: Place) {
    await page.getByRole("button", { name: "Enter the address" }).click();
    await page.getByRole("combobox", { name: "Address" }).fill(place.name);
    await page.getByRole("option", { name: new RegExp(place.name) }).click();
    await page.getByRole("button", { name: `Confirm the ${stop}` }).click();
    await expect(page.getByRole("button", { name: `Change the ${stop}` })).toBeVisible();
}

/** Send the filled order form and return the number of the order. */
export async function sendOrder(page: Page) {
    await expect(page.getByText(/^about /)).toBeVisible();
    await page.getByRole("button", { name: "Place order" }).click();
    await expect(page).toHaveURL(/\/customer\/orders\/\d+\/track/);
    return Number(/orders\/(\d+)/.exec(page.url())![1]);
}

export async function placeOrder(page: Page, from: Place, to: Place) {
    await page.goto("/customer/new");
    await choosePlace(page, "pickup", from);
    await choosePlace(page, "drop-off", to);
    await page.getByLabel(/What are you sending/).fill("End-to-end test parcel");
    return sendOrder(page);
}

/** Take another map type and wait until the map shows it. */
export async function chooseMap(page: Page, name: "Standard" | "Satellite" | "Dark") {
    await page.getByRole("button", { name: /^Map type/ }).click();
    await page.getByRole("radio", { name }).click();
    await page.keyboard.press("Escape");
    await expect(page.locator(`[data-map-look="${name.toLowerCase()}"]`)).toBeVisible();
}

/** Start working with the simulated vehicle, at full speed. */
export async function goOnline(page: Page) {
    await page.goto("/rider");
    const start = page.getByRole("button", { name: /simulated GPS/ });
    // After a reload the simulator may already be running again.
    await page.getByText("Simulated vehicle").or(start).first().waitFor();
    if (await start.isVisible()) {
        await start.click();
        // The simulated vehicle starts where the server saw the rider last.
        await page.getByRole("dialog").getByRole("button", { name: "Start here" }).click();
    }
    await expect(page.getByText("You are online")).toBeVisible();
    await expect(page.getByText("Position is live")).toBeVisible();
    await page.getByRole("button", { name: "120 km/h" }).click();
}

/** Ask the API directly, with the session of a signed-in page. It never goes through the app's code. */
export async function askApi(page: Page, method: "GET" | "POST", path: string, body?: unknown) {
    return page.evaluate(async ([verb, url, data]) => {
        const csrf = (await (await fetch("/api/auth/csrf/")).json() as { csrf_token: string }).csrf_token;
        const renewed = await navigator.locks.request("trackpulse-auth", () => fetch("/api/auth/refresh/", { method: "POST", headers: { "X-CSRFToken": csrf } }));
        const { access_token } = await renewed.json() as { access_token: string };
        const response = await fetch(url as string, {
            method: verb as string, body: data === undefined ? undefined : JSON.stringify(data),
            headers: { Authorization: `Bearer ${access_token}`, "X-CSRFToken": csrf, "Content-Type": "application/json" },
        });
        return { status: response.status, body: await response.json().catch(() => null) as unknown };
    }, [method, path, body] as const);
}
