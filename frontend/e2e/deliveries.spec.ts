import { expect, type Page, test } from "@playwright/test";

import { askApi, chooseMap, choosePlace, goOnline, openAs, type Person, PEOPLE, placeOrder, PLACES, sendOrder } from "./support/world";

/**
 * Five people work with the same system at the same time. Nothing is faked on this way: the riders'
 * positions go through Django, Kafka, Redis and the WebSockets before a customer sees them.
 */
test.describe.configure({ mode: "serial" });

const PHONE = { viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true };
/** Customer B stands where rider B waits. */
const IN_PEOPLES_COLONY = {
    geolocation: { latitude: PLACES.peoplesColony.lat, longitude: PLACES.peoplesColony.lng, accuracy: 18 }, permissions: ["geolocation"],
};

const pages = {} as Record<Person, Page>;
const orders = { a: 0, b: 0, elsewhere: 0 };
let deliveredBefore = 0;

const offerOn = (page: Page) => page.getByRole("region", { name: "New delivery offer" });
const metric = (label: string) => pages.dispatcher.locator(`[data-metric="${label}"] [data-value]`);

/** Put a rider somewhere. Their simulated vehicle starts at the last place that the server knows. */
async function standAt(page: Page, { lat, lng }: { lat: number; lng: number }) {
    const answer = await askApi(page, "POST", "/api/riders/me/location/", {
        latitude: lat.toFixed(6), longitude: lng.toFixed(6), accuracy_meters: 5, recorded_at: new Date(Date.now() - 1500).toISOString(),
    });
    expect(answer.status).toBe(202);
    await expect.poll(async () => {
        const { body } = await askApi(page, "GET", "/api/riders/me/");
        return (body as { rider: { latest_location: { latitude: string } | null } }).rider.latest_location?.latitude;
    }).toBe(lat.toFixed(6));
}

async function step(page: Page, name: string, next: string | RegExp) {
    await page.getByRole("button", { name, exact: true }).click();
    await expect(page.getByText(next).first()).toBeVisible();
}

test.beforeAll(async ({ browser }) => {
    for (const person of Object.keys(PEOPLE) as Person[]) {
        pages[person] = await openAs(browser, person, person.startsWith("rider") ? PHONE : person === "customerB" ? IN_PEOPLES_COLONY : {});
    }
    // An order that an interrupted run left behind would go to the riders first.
    for (const customer of [pages.customerA, pages.customerB]) {
        const { body } = await askApi(customer, "GET", "/api/orders/?group=active&page_size=50");
        for (const { delivery } of (body as { results: { delivery: { id: number; can_cancel: boolean } }[] }).results) {
            if (delivery.can_cancel) {
                await askApi(customer, "POST", `/api/customer/deliveries/${delivery.id}/cancel/`, {});
            }
        }
    }
    // The first route after a start of the server loads the road network, which can take half a minute.
    const { civilLines: from, civilLinesSouth: to } = PLACES;
    const { status } = await askApi(pages.customerA, "POST", "/api/routes/preview/", {
        origin_latitude: from.lat, origin_longitude: from.lng, destination_latitude: to.lat, destination_longitude: to.lng,
    });
    expect(status).toBe(200);
});

test.afterAll(async () => {
    for (const person of ["riderA", "riderB"] as const) {
        await pages[person]?.goto("/rider");
        await pages[person]?.getByRole("button", { name: "Go offline" }).click({ timeout: 10_000 }).catch(() => {});
    }
    await Promise.all(Object.values(pages).map((page) => page.context().close()));
});

test("everybody lands on their own pages and cannot open those of others", async () => {
    await expect(pages.customerA).toHaveURL(/\/customer$/);
    await expect(pages.riderA).toHaveURL(/\/rider$/);
    await expect(pages.dispatcher).toHaveURL(/\/dispatch$/);

    await pages.riderB.goto("/dispatch/jobs");
    await expect(pages.riderB).toHaveURL(/\/rider$/);
    expect((await askApi(pages.riderB, "GET", "/api/dispatch/jobs/")).status).toBe(403);
    expect((await askApi(pages.customerA, "GET", "/api/analytics/overview/")).status).toBe(403);
});

test("riders go online and appear on the dispatcher's map", async () => {
    await standAt(pages.riderA, { lat: PLACES.civilLines.lat + 0.004, lng: PLACES.civilLines.lng });
    await standAt(pages.riderB, { lat: PLACES.peoplesColony.lat + 0.002, lng: PLACES.peoplesColony.lng });
    await goOnline(pages.riderA);
    await goOnline(pages.riderB);

    await pages.dispatcher.goto("/dispatch/fleet");
    for (const rider of ["riderA", "riderB"] as const) {
        await expect(pages.dispatcher.getByRole("button", { name: new RegExp(`${PEOPLE[rider]}.*Available`) })).toBeVisible();
    }
});

test("the pickup is where the customer confirms the pin, not where they stand", async () => {
    const { customerB } = pages;
    await customerB.goto("/customer/new");
    await customerB.getByRole("button", { name: "Use my current location" }).click();
    await expect(customerB.getByText(/accurate to about 18 m/)).toBeVisible();
    await customerB.waitForTimeout(900);

    // The parcel lies in Civil Lines. Both places fit on the map after some steps back.
    const [zoom, steps] = [16.5, 5];
    for (let step = 0; step < steps; step += 1) {
        await customerB.getByRole("button", { name: "Zoom out" }).click();
        await customerB.waitForTimeout(450);
    }
    const pixels = (512 * 2 ** (zoom - steps)) / 360;
    const { civilLines: to, peoplesColony: from } = PLACES;
    const map = (await customerB.getByRole("region", { name: "Choose the places on the map" }).boundingBox())!;
    await customerB.mouse.click(
        map.x + map.width / 2 + (to.lng - from.lng) * pixels,
        map.y + map.height / 2 - ((to.lat - from.lat) / Math.cos((to.lat * Math.PI) / 180)) * pixels,
    );
    await expect(customerB.getByText(/accurate to about/)).toBeHidden();
    await customerB.getByRole("button", { name: "Confirm the pickup" }).click();
    await choosePlace(customerB, "drop-off", PLACES.civilLinesSouth);
    const request = customerB.waitForRequest((each) => each.method() === "POST" && each.url().endsWith("/api/orders/"));
    orders.elsewhere = await sendOrder(customerB);

    const sent = (await request).postDataJSON() as Record<string, string>;
    expect(Math.abs(Number(sent.pickup_latitude) - to.lat)).toBeLessThan(0.001);
    expect(Math.abs(Number(sent.pickup_longitude) - to.lng)).toBeLessThan(0.001);
    const { body } = await askApi(customerB, "GET", `/api/orders/${orders.elsewhere}/`);
    expect((body as { order: object }).order).toMatchObject({ pickup_latitude: sent.pickup_latitude, pickup_longitude: sent.pickup_longitude });
});

test("the rider next to the pickup is asked first, then the next one, and a cancelled order disappears from them", async () => {
    const number = orders.elsewhere;
    // The dispatch worker has its own copy of the road network, which it loads for its first job.
    await expect(offerOn(pages.riderA)).toContainText(`Order #${number}`, { timeout: 90_000 });
    await offerOn(pages.riderA).getByRole("button", { name: "Reject" }).click();
    await pages.riderA.getByLabel(/Reason/).fill("Flat tyre");
    await pages.riderA.getByRole("alertdialog").getByRole("button", { name: "Reject" }).click();
    await expect(offerOn(pages.riderA)).toBeHidden();

    await expect(offerOn(pages.riderB)).toContainText(`Order #${number}`, { timeout: 40_000 });
    await pages.customerB.getByRole("button", { name: "Cancel order" }).click();
    await pages.customerB.getByRole("alertdialog").getByRole("button", { name: "Cancel the order" }).click();
    await expect(pages.customerB.getByText("The order was cancelled.")).toBeVisible();

    // The rider may still see the offer for a moment. Accepting it must not work any more.
    const accept = offerOn(pages.riderB).getByRole("button", { name: "Accept" });
    if (await accept.isVisible()) {
        await accept.click({ timeout: 3000 }).catch(() => {});
    }
    await expect(offerOn(pages.riderB)).toBeHidden({ timeout: 40_000 });
    await pages.riderB.goto("/rider/delivery");
    await expect(pages.riderB.getByText("You have no delivery right now")).toBeVisible();

    await pages.dispatcher.goto(`/dispatch/jobs?order=${number}`);
    await pages.dispatcher.getByRole("row", { name: /Open dispatch job/ }).click();
    await expect(pages.dispatcher.getByText("“Flat tyre”")).toBeVisible();
});

test("two customers order, and the nearest rider gets each order", async () => {
    await pages.dispatcher.goto("/dispatch");
    deliveredBefore = Number(await metric("Delivered today").textContent());

    orders.a = await placeOrder(pages.customerA, PLACES.civilLines, PLACES.civilLinesSouth);
    await expect(offerOn(pages.riderA)).toContainText(`Order #${orders.a}`, { timeout: 40_000 });
    await offerOn(pages.riderA).getByRole("button", { name: "Accept" }).click();
    await expect(pages.riderA).toHaveURL(/\/rider\/delivery/);
    await expect(pages.customerA.getByText("Rider assigned").first()).toBeVisible();

    orders.b = await placeOrder(pages.customerB, PLACES.peoplesColony, PLACES.kashmirRoad);
    await expect(offerOn(pages.riderB)).toContainText(`Order #${orders.b}`, { timeout: 40_000 });
    await offerOn(pages.riderB).getByRole("button", { name: "Accept" }).click();
    await expect(pages.customerB.getByText(PEOPLE.riderB)).toBeVisible();
});

test("the customer sees the rider move on the road, and nobody else's rider", async () => {
    const { riderA, customerA, customerB, dispatcher } = pages;
    // Slowly, so that the way is long enough for everything that has to be seen.
    await riderA.getByRole("button", { name: "30 km/h" }).click();
    await step(riderA, "Drive to the pickup", "Heading to pickup");
    const distance = customerA.getByTestId("distance-left");
    await expect(distance).toBeVisible({ timeout: 60_000 });
    const marker = customerA.getByRole("img", { name: "Position of the rider" });
    const first = { place: await marker.boundingBox(), left: await distance.textContent() };
    await expect.poll(() => distance.textContent(), { timeout: 30_000 }).not.toBe(first.left);
    await expect.poll(() => marker.boundingBox()).not.toEqual(first.place);
    await expect(customerA.getByText(/^GPS (just now|\d s ago)$/)).toBeVisible();

    // Another map type exchanges the streets and nothing else.
    const started: string[] = [];
    customerA.on("websocket", (socket) => started.push(socket.url()));
    customerA.on("request", (request) => started.push(...(request.url().includes("/api/") ? [request.url()] : [])));
    await chooseMap(customerA, "Satellite");
    await chooseMap(customerA, "Dark");
    const left = await distance.textContent();
    await expect.poll(() => distance.textContent(), { timeout: 30_000 }).not.toBe(left);
    await expect(marker).toBeVisible();
    expect(started).toEqual([]);
    await chooseMap(riderA, "Satellite");
    await expect(riderA.getByText("Position is live")).toBeVisible();
    await expect(riderA.getByRole("button", { name: "Stop following the rider" })).toBeVisible();

    await customerB.goto(`/customer/orders/${orders.a}/track`);
    await expect(customerB.getByText("There is nothing at this address")).toBeVisible();
    const { body } = await askApi(customerA, "GET", `/api/orders/${orders.a}/`);
    const deliveryId = (body as { order: { delivery: { id: number } } }).order.delivery.id;
    expect((await askApi(customerB, "POST", `/api/live/deliveries/${deliveryId}/ticket/`)).status).toBe(404);

    await dispatcher.goto("/dispatch/fleet");
    await dispatcher.getByRole("button", { name: new RegExp(PEOPLE.riderA) }).click();
    await expect(dispatcher.getByText(`Order #${orders.a}`)).toBeVisible();
    await chooseMap(dispatcher, "Satellite");
    await expect(dispatcher.getByText(`Order #${orders.a}`)).toBeVisible();
    await expect(dispatcher.getByRole("button", { name: "Stop following the rider" })).toBeVisible();
    await riderA.getByRole("button", { name: "120 km/h" }).click();
});

test("geofence and handover code are enforced until the parcel is delivered", async () => {
    const { riderA, customerA } = pages;
    await expect(riderA.getByText("Has arrived")).toBeVisible({ timeout: 90_000 });
    await step(riderA, "I am at the pickup", "I have the parcel");
    await step(riderA, "I have the parcel", "Drive to the destination");
    await expect(customerA.getByRole("button", { name: "Cancel order" })).toBeHidden();
    await step(riderA, "Drive to the destination", "I am at the destination");

    // The rider has just left, so they are too far away.
    await riderA.getByRole("button", { name: "I am at the destination" }).click();
    await expect(riderA.getByRole("alert").filter({ hasText: "Come within 100 metres" })).toBeVisible();
    await expect(riderA.getByText("Has arrived")).toBeVisible({ timeout: 90_000 });
    await step(riderA, "I am at the destination", "Handover code");

    await riderA.getByLabel("Handover code").fill("000000");
    await riderA.getByRole("button", { name: "Complete the delivery" }).click();
    await expect(riderA.getByText(/has not opened their code yet/)).toBeVisible();

    await customerA.getByRole("button", { name: "Show my code" }).click();
    const code = (await customerA.locator("[aria-live=polite] p").first().textContent())!.replace(/\D/g, "");
    expect(code).toHaveLength(6);
    await riderA.getByLabel("Handover code").fill(code === "111111" ? "222222" : "111111");
    await riderA.getByRole("button", { name: "Complete the delivery" }).click();
    await expect(riderA.getByText("This code is wrong. 4 attempts are left.")).toBeVisible();
    await riderA.getByLabel("Handover code").fill(code);
    await riderA.getByRole("button", { name: "Complete the delivery" }).click();
    await expect(riderA).toHaveURL(/\/rider$/);
    await expect(riderA.getByText("You are online")).toBeVisible();
});

test("the end of a delivery ends the tracking and reaches everybody's numbers", async () => {
    const { customerA, dispatcher } = pages;
    await expect(customerA.getByText("The parcel was handed over.")).toBeVisible();
    // The rider still drives around, but that is none of this customer's business any more.
    await expect(customerA.getByRole("img", { name: "Position of the rider" })).toBeHidden();
    const { body } = await askApi(customerA, "GET", `/api/orders/${orders.a}/`);
    const deliveryId = (body as { order: { delivery: { id: number } } }).order.delivery.id;
    expect((await askApi(customerA, "POST", `/api/live/deliveries/${deliveryId}/ticket/`)).status).toBe(409);

    await customerA.getByRole("button", { name: /^Notifications/ }).click();
    const list = customerA.getByRole("dialog", { name: "Notifications" });
    for (const title of ["Order confirmed", "Rider assigned", "Order on the way", "Order delivered"]) {
        await expect(list.getByRole("button", { name: new RegExp(`${title}.*#${orders.a}\\b`) })).toHaveCount(1);
    }

    await dispatcher.goto("/dispatch");
    await expect.poll(async () => Number(await metric("Delivered today").textContent()), { timeout: 30_000 }).toBeGreaterThan(deliveredBefore);
});

test("a reported problem waits for the dispatcher, who sends the parcel to another rider", async () => {
    const { riderB, customerB, dispatcher } = pages;
    await customerB.goto(`/customer/orders/${orders.b}/track`);
    await riderB.goto("/rider/delivery");
    await riderB.getByRole("button", { name: "Report a problem" }).click();
    await riderB.getByRole("combobox", { name: "What happened?" }).click();
    await riderB.getByRole("option", { name: "Breakdown or accident" }).click();
    await riderB.getByLabel(/Details/).fill("The chain is broken");
    await riderB.getByRole("button", { name: "Send the report" }).click();
    await expect(riderB.getByText("Wait for the dispatcher")).toBeVisible();
    await expect(customerB.getByText("The rider reported a problem", { exact: true })).toBeVisible();

    await dispatcher.goto("/dispatch/exceptions");
    await expect(dispatcher.getByText("The chain is broken")).toBeVisible();
    await dispatcher.getByRole("button", { name: "Find another rider" }).first().click();
    await dispatcher.getByRole("alertdialog").getByRole("button", { name: "Find another rider" }).click();
    await expect(dispatcher.getByText("The chain is broken")).toBeHidden();

    await expect(offerOn(pages.riderA)).toContainText(`Order #${orders.b}`, { timeout: 40_000 });
    await expect(pages.riderB.getByText(`Order #${orders.b} is no longer yours`)).toBeVisible();
    await customerB.getByRole("button", { name: "Cancel order" }).click();
    await customerB.getByRole("alertdialog").getByRole("button", { name: "Cancel the order" }).click();
    await expect(customerB.getByText("The order was cancelled.")).toBeVisible();
});
