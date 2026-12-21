import type { SymbolLayerSpecification } from "maplibre-gl";

const KEY = "trackpulse-map-style";
const STYLE = {
    version: 8,
    glyphs: "https://provider.example/{fontstack}/{range}.pbf",
    sources: { streets: { type: "vector", url: "https://provider.example/streets" } },
    layers: [
        { id: "background", type: "background", paint: { "background-color": "#ffffff" } },
        { id: "imagery", type: "raster", source: "pictures" },
        { id: "towns", type: "symbol", source: "streets", layout: { "text-field": ["get", "name"], "text-font": ["case", ["has", "big"], ["literal", ["Fancy Semibold", "Arial Bold"]], ["literal", ["Fancy Italic"]]] } },
        { id: "shops", type: "symbol", source: "streets", layout: { "text-field": "{name}" } },
        { id: "numbers", type: "symbol", source: "streets", filter: ["<=", ["get", "ref_length"], 6], layout: { "icon-image": "shield" } },
    ],
};
const answer = (data: unknown, status = 200) => new Response(JSON.stringify(data), { status });

/** The choice and the loaded styles live in the module, so every test gets a new one, like a new visit. */
async function visit() {
    vi.resetModules();
    return { ...(await import("./map-styles")), config: (await import("@/services/env")).config };
}

const fetcher = vi.fn<typeof fetch>();
beforeEach(() => {
    localStorage.clear();
    fetcher.mockReset();
    vi.stubGlobal("fetch", fetcher);
});
afterEach(() => vi.unstubAllGlobals());

test("the first visit shows the standard map, and a choice is kept for the next ones", async () => {
    const first = await visit();
    expect(first.useMapStyle.getState().chosen).toBe("standard");
    first.chooseMapStyle("satellite");
    expect((await visit()).useMapStyle.getState().chosen).toBe("satellite");

    localStorage.setItem(KEY, "terrain");
    expect((await visit()).useMapStyle.getState().chosen).toBe("standard");
});

test("a style that does not work is replaced, but it stays the choice of the user", async () => {
    const { chooseMapStyle, markBroken, styleInUse, useMapStyle } = await visit();
    const inUse = () => styleInUse(useMapStyle.getState());
    chooseMapStyle("satellite");
    markBroken("satellite");
    expect(inUse()).toBe("standard");
    expect(localStorage.getItem(KEY)).toBe("satellite");
    // Choosing it again is also a way to try it again.
    chooseMapStyle("satellite");
    expect(inUse()).toBe("satellite");
});

test("without an address there is no satellite map, and the night map needs none", async () => {
    const { config, isConfigured, loadMapStyle, styleInUse } = await visit();
    config.mapStyles.satellite = "";
    expect(isConfigured("satellite")).toBe(false);
    expect(styleInUse({ chosen: "satellite", broken: {} })).toBe("standard");
    expect(isConfigured("dark")).toBe(true);
    expect((await loadMapStyle("dark")).layers.length).toBeGreaterThan(10);
    expect(fetcher).not.toHaveBeenCalled();
});

test("a style is loaded once for all maps, and again only after a failure", async () => {
    const { loadMapStyle } = await visit();
    fetcher.mockRejectedValueOnce(new TypeError("offline"));
    await expect(loadMapStyle("standard")).rejects.toThrow("offline");
    fetcher.mockResolvedValueOnce(answer({ message: "wrong key" }, 401));
    await expect(loadMapStyle("standard")).rejects.toThrow("status 401");
    fetcher.mockResolvedValueOnce(answer({ hello: "world" }));
    await expect(loadMapStyle("standard")).rejects.toThrow("no map style");
    fetcher.mockResolvedValueOnce(answer(STYLE));
    const [one, two] = await Promise.all([loadMapStyle("standard"), loadMapStyle("standard")]);
    expect(one).toBe(two);
    expect(fetcher).toHaveBeenCalledTimes(4);
});

test("all styles use the same fonts, so our own names appear with every provider", async () => {
    const { loadMapStyle } = await visit();
    fetcher.mockImplementation(async () => answer(STYLE));
    const standard = await loadMapStyle("standard");
    const satellite = await loadMapStyle("satellite");
    expect(satellite.glyphs).toBe(standard.glyphs);
    expect((await loadMapStyle("dark")).glyphs).toBe(standard.glyphs);
    const fontOf = (id: string) => (satellite.layers.find((layer) => layer.id === id) as SymbolLayerSpecification).layout?.["text-font"];
    expect(fontOf("towns")).toEqual(["case", ["has", "big"], ["literal", ["Noto Sans Bold"]], ["literal", ["Noto Sans Italic"]]]);
    expect(fontOf("shops")).toEqual(["Noto Sans Regular"]);
    expect(fontOf("numbers")).toBeUndefined();
});

test("satellite pictures lie on a dark ground, and roads without a number cause no warnings", async () => {
    const { loadMapStyle } = await visit();
    fetcher.mockResolvedValue(answer(STYLE));
    const { layers } = await loadMapStyle("satellite");
    expect(layers.map((layer) => layer.id)).toEqual(["background", "imagery", "towns", "shops", "numbers"]);
    expect(layers[0]).toMatchObject({ type: "background", paint: { "background-color": "#2b2a25" } });
    expect(layers.at(-1)).toMatchObject({ filter: ["<=", ["coalesce", ["get", "ref_length"], 99], 6] });
});

test("the satellite pictures that need no account are used for local development only", async () => {
    expect((await visit()).config.mapStyles.satellite).toContain("tiles.stadiamaps.com");
    vi.stubGlobal("window", Object.create(window, { location: { value: { hostname: "trackpulse.example" } } }));
    expect((await visit()).config.mapStyles.satellite).toBe("");
});
