import { config } from "@/services/env";

import { addressAt } from "./api";

const here = { lng: 74.19171, lat: 32.1742 };
const fetcher = vi.fn<typeof fetch>();
const found = (properties: object, [lng, lat] = [here.lng, here.lat]) =>
    fetcher.mockResolvedValue(new Response(JSON.stringify({ features: [{ geometry: { coordinates: [lng, lat] }, properties }] })));
const ask = () => addressAt(here, new AbortController().signal);

beforeEach(() => {
    config.geocoderUrl = "https://geocoder.example";
    vi.stubGlobal("fetch", fetcher);
});
afterEach(() => vi.unstubAllGlobals());

test("a building next to the pin is the address", async () => {
    found({ type: "house", name: "Trust Plaza", housenumber: "12", street: "GT Road", district: "Civil Lines", city: "Gujranwala" });
    await expect(ask()).resolves.toEqual({ text: "Trust Plaza, 12 GT Road, Civil Lines, Gujranwala", rough: false });
    expect(String(fetcher.mock.lastCall![0])).toContain("lat=32.174200&lon=74.191710");
});

test("a building further away is only a landmark, and an area alone is not enough for a rider", async () => {
    found({ type: "house", name: "Trust Plaza", city: "Gujranwala" }, [here.lng + 0.001, here.lat]);
    await expect(ask()).resolves.toEqual({ text: "Near Trust Plaza, Gujranwala", rough: false });
    found({ type: "district", name: "Civil Lines", city: "Gujranwala" });
    await expect(ask()).resolves.toEqual({ text: "Civil Lines, Gujranwala", rough: true });
});

test("nothing is made up where nothing has a name", async () => {
    fetcher.mockResolvedValue(new Response(JSON.stringify({ features: [] })));
    await expect(ask()).resolves.toBeNull();
    found({ type: "house" });
    await expect(ask()).resolves.toBeNull();
    fetcher.mockResolvedValue(new Response("", { status: 503 }));
    await expect(ask()).rejects.toThrow("503");
});
