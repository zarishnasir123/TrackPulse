import { expect, type Page, test } from "@playwright/test";

import { chooseMap, choosePlace, openAs, PLACES } from "./support/world";

const STADIA = "https://tiles.stadiamaps.com/**";
const CIVIL_LINES = { latitude: PLACES.civilLines.lat, longitude: PLACES.civilLines.lng, accuracy: 24 };

const mapOf = (page: Page) => page.locator("[data-map-look]");

/** Where the pins are on the screen. They only stay there if the map keeps its centre and its zoom. */
const pins = (page: Page) => Promise.all(["Pickup", "Drop-off"].map((name) => page.getByRole("img", { name, exact: true }).boundingBox()));

test("another map type changes the streets and nothing else, and it is remembered", async ({ browser }) => {
    const page = await openAs(browser, "customerA");
    const errors: string[] = [];
    page.on("console", (message) => errors.push(...(message.type() === "error" ? [message.text()] : [])));
    page.on("pageerror", (error) => errors.push(error.message));
    await page.goto("/customer/new");
    await expect(mapOf(page)).toHaveAttribute("data-map-look", "standard");
    await choosePlace(page, "pickup", PLACES.civilLines);
    await choosePlace(page, "drop-off", PLACES.kashmirRoad);
    await page.getByLabel(/What are you sending/).fill("Two books");
    await expect(page.getByText(/^about /)).toBeVisible();
    await page.waitForTimeout(1000);

    const before = await pins(page);
    const started: string[] = [];
    page.on("websocket", (socket) => started.push(socket.url()));
    page.on("request", (request) => started.push(...(request.url().includes("/api/") ? [request.url()] : [])));
    await chooseMap(page, "Satellite");
    // The keyboard alone is enough.
    await page.getByRole("button", { name: "Map type: Satellite" }).press("Enter");
    await page.getByRole("radio", { name: "Satellite" }).press("ArrowRight", { delay: 60 });
    await expect(mapOf(page)).toHaveAttribute("data-map-look", "dark");
    await page.keyboard.press("Escape");
    for (const name of ["Standard", "Satellite", "Dark", "Standard", "Satellite", "Dark"] as const) {
        await page.getByRole("button", { name: /^Map type/ }).click();
        await page.getByRole("radio", { name }).click();
        await page.keyboard.press("Escape");
    }
    await expect(mapOf(page)).toHaveAttribute("data-map-look", "dark");
    expect(await pins(page)).toEqual(before);
    await expect(page.getByText("Confirmed", { exact: true })).toHaveCount(2);
    await expect(page.getByLabel(/What are you sending/)).toHaveValue("Two books");
    expect(started).toEqual([]);

    await page.reload();
    await expect(mapOf(page)).toHaveAttribute("data-map-look", "dark");
    expect(errors).toEqual([]);
    await page.context().close();
});

test("without satellite pictures the standard map takes over until they are back", async ({ browser }) => {
    const page = await openAs(browser, "customerA");
    await page.context().route(STADIA, (route) => route.fulfill({ status: 401, body: "" }));
    await page.goto("/customer/new");
    await page.getByRole("button", { name: /^Map type/ }).click();
    await page.getByRole("radio", { name: "Satellite" }).click();
    const message = page.getByText("The satellite map is not available. This is the standard map.");
    await expect(message).toBeVisible();
    await expect(page.getByRole("radio", { name: /Satellite.*Not available/ })).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(mapOf(page)).toHaveAttribute("data-map-look", "standard");

    await page.context().unroute(STADIA);
    await page.context().route(STADIA, (route) => route.fulfill({ json: { version: 8, sources: {}, layers: [] } }));
    await page.getByRole("button", { name: "Try again" }).click();
    await expect(mapOf(page)).toHaveAttribute("data-map-look", "satellite");
    await expect(message).toBeHidden();
    await page.context().close();
});

test("a customer who refuses the location orders by address, and may change their mind", async ({ browser }) => {
    const page = await openAs(browser, "customerA", { geolocation: CIVIL_LINES, permissions: [] });
    await page.goto("/customer/new");
    await page.getByRole("button", { name: "Use my current location" }).click();
    await expect(page.getByText(/Your browser blocks the location.*enter the address instead/)).toBeVisible();
    await choosePlace(page, "pickup", PLACES.kashmirRoad);

    await page.context().grantPermissions(["geolocation"]);
    await page.getByRole("button", { name: "Use my current location" }).click();
    await expect(page.getByLabel("Address", { exact: true })).toHaveValue(/Civil Lines/);
    await expect(page.getByRole("img", { name: "Your location, accurate to about 24 metres" })).toBeVisible();
    await expect(page.getByText("32.17420, 74.19171")).toBeVisible();
    // The pickup that was confirmed before is still where it was.
    await expect(page.getByText("32.14597, 74.20575")).toBeVisible();
    await page.getByRole("button", { name: "Confirm the drop-off" }).click();
    await expect(page.getByText("Confirmed", { exact: true })).toHaveCount(2);

    await page.getByRole("button", { name: "Set pickup" }).click();
    await page.getByRole("alertdialog").getByRole("button", { name: "Back" }).click();
    await expect(page.getByText("Confirmed", { exact: true })).toHaveCount(2);
    await page.context().close();
});

test("the place stays usable when its address is unknown or only roughly known", async ({ browser }) => {
    const page = await openAs(browser, "customerA", { geolocation: { ...CIVIL_LINES, accuracy: 900 }, permissions: ["geolocation"] });
    await page.context().route("https://photon.komoot.io/reverse**", (route) => route.abort());
    await page.goto("/customer/new");
    await page.getByRole("button", { name: "Use my current location" }).click();
    await expect(page.getByText("The address search doesn't answer. Please describe the place yourself.")).toBeVisible();
    await expect(page.getByText("Your location is only roughly known")).toBeVisible();
    const confirm = page.getByRole("button", { name: "Confirm the pickup" });
    await expect(confirm).toBeDisabled();
    await page.getByLabel("Address", { exact: true }).fill("Blue gate behind the mosque");

    // Dragging the pin makes it exact, and keeps the words of the customer.
    const pin = (await page.getByRole("img", { name: /^Pickup/ }).boundingBox())!;
    const [x, y] = [pin.x + pin.width / 2, pin.y + pin.height / 2];
    await page.mouse.move(x, y);
    await page.mouse.down();
    await page.mouse.move(x - 60, y - 40, { steps: 8 });
    await page.mouse.up();
    await expect(page.getByText("Your location is only roughly known")).toBeHidden();
    await expect(page.getByText("32.17420, 74.19171")).toBeHidden();
    await confirm.click();
    await expect(page.getByText("Blue gate behind the mosque")).toBeVisible();
    await page.context().close();
});
