import { act, renderHook, waitFor } from "@testing-library/react";
import type { GeoJSONSourceSpecification, Map as MapLibreMap, StyleSpecification } from "maplibre-gl";

import { chooseMapStyle, loadMapStyle, type MapStyle, useMapStyle } from "./map-styles";
import { keepOwnLayers, useBaseStyle } from "./use-base-style";

vi.mock("./map-styles", async (original) => ({ ...(await original<typeof import("./map-styles")>()), loadMapStyle: vi.fn() }));

const style = (name: string, source: StyleSpecification["sources"][string]): StyleSpecification =>
    ({ version: 8, name, sources: { [name]: source }, layers: [{ id: `${name}-layer`, type: "background" }] });
const STYLES: Record<MapStyle, StyleSpecification> = {
    standard: style("streets", { type: "vector", url: "https://tiles.example/streets" }),
    satellite: style("pictures", { type: "raster", url: "https://tiles.example/pictures" }),
    dark: style("streets", { type: "vector", url: "https://tiles.example/streets" }),
};

function fakeMap() {
    const listeners: Record<string, Set<(event: object) => void>> = { error: new Set(), sourcedata: new Set() };
    const fire = (name: string, event: object) => act(() => listeners[name]!.forEach((listener) => listener(event)));
    const map = {
        // A style without a version stands for one that MapLibre refuses.
        setStyle: vi.fn((next: StyleSpecification) => next.version ?? listeners.error!.forEach((listener) => listener({}))),
        isSourceLoaded: vi.fn(() => true),
        on: (name: string, listener: (event: object) => void) => listeners[name]!.add(listener),
        off: (name: string, listener: (event: object) => void) => listeners[name]!.delete(listener),
    };
    return {
        ...map,
        map: map as unknown as MapLibreMap,
        fails: (sourceId: string) => fire("error", { sourceId }),
        arrives: (sourceId: string, state = "loaded") => fire("sourcedata", { sourceId, tile: { state } }),
        names: () => map.setStyle.mock.calls.map(([shown]) => (shown as StyleSpecification).name),
    };
}

async function showMap(chosen: MapStyle = "standard") {
    useMapStyle.setState({ chosen, broken: {} });
    const fake = fakeMap();
    const { result } = renderHook(() => useBaseStyle(fake.map));
    await waitFor(() => expect(result.current.shown).toBe(chosen));
    return { ...fake, result };
}

const setOnline = (online: boolean) => vi.spyOn(navigator, "onLine", "get").mockReturnValue(online);

beforeEach(() => {
    vi.mocked(loadMapStyle).mockImplementation(async (name) => STYLES[name]);
    setOnline(true);
});

test("a new style keeps the routes and riders on top, exactly once", () => {
    const route: GeoJSONSourceSpecification = { type: "geojson", data: { type: "FeatureCollection", features: [] } };
    const previous: StyleSpecification = {
        version: 8,
        sources: { ...STYLES.standard.sources, route },
        layers: [...STYLES.standard.layers, { id: "roads", type: "line", source: "streets", "source-layer": "road" }, { id: "route-line", type: "line", source: "route" }],
    };
    const next = keepOwnLayers(["streets"])(previous, STYLES.satellite);
    expect(Object.keys(next.sources)).toEqual(["pictures", "route"]);
    expect(next.layers.map((layer) => layer.id)).toEqual(["pictures-layer", "route-line"]);
    expect(keepOwnLayers([])(undefined, STYLES.dark)).toBe(STYLES.dark);
});

test("after quick clicks the last choice wins, whatever arrives first", async () => {
    const { names, result } = await showMap();
    const arrive: Partial<Record<MapStyle, () => void>> = {};
    vi.mocked(loadMapStyle).mockImplementation((name) => new Promise((resolve) => {
        arrive[name] = () => resolve(STYLES[name]);
    }));
    act(() => chooseMapStyle("satellite"));
    act(() => chooseMapStyle("dark"));
    await act(async () => arrive.dark!());
    await act(async () => arrive.satellite!());
    expect(result.current.shown).toBe("dark");
    expect(names()).toEqual(["streets", "streets"]);
});

test("a satellite map without pictures gives way to the standard map", async () => {
    const { fails, names, result } = await showMap("satellite");
    fails("route");
    expect(useMapStyle.getState().broken).toEqual({});
    // One single tile is all that a small map needs.
    fails("pictures");
    await waitFor(() => expect(result.current.shown).toBe("standard"));
    expect(names()).toEqual(["pictures", "streets"]);
    expect(result.current.streetsMissing).toBe(false);

    act(() => result.current.retry());
    await waitFor(() => expect(result.current.shown).toBe("satellite"));
});

test("single tiles may be missing, but not one after the other", async () => {
    const { arrives, fails, result } = await showMap("satellite");
    arrives("pictures");
    for (const step of [fails, fails, fails, arrives, fails, fails, fails]) {
        step("pictures");
    }
    // At the highest zoom levels many places have no picture of their own. That is no failure.
    arrives("pictures", "errored");
    expect(useMapStyle.getState().broken).toEqual({});
    fails("pictures");
    await waitFor(() => expect(result.current.shown).toBe("standard"));
});

test("a style with mistakes is refused by the map, and the standard map stays", async () => {
    const { result } = await showMap();
    vi.mocked(loadMapStyle).mockImplementation(async (name) => (name === "dark" ? { ...STYLES.dark, version: undefined } as unknown as StyleSpecification : STYLES[name]));
    act(() => chooseMapStyle("dark"));
    await waitFor(() => expect(useMapStyle.getState().broken).toEqual({ dark: true }));
    expect(result.current).toMatchObject({ shown: "standard", streetsMissing: false });
});

test("a style that can't be loaded is replaced, and without the standard map the streets are missing", async () => {
    vi.mocked(loadMapStyle).mockRejectedValue(new Error("status 500"));
    useMapStyle.setState({ chosen: "satellite", broken: {} });
    const { result } = renderHook(() => useBaseStyle(fakeMap().map));
    await waitFor(() => expect(result.current.streetsMissing).toBe(true));
    expect(result.current).toMatchObject({ shown: null, wanted: "standard" });
});

test("without a network the choice stays, and the gaps are filled when it is back", async () => {
    const { arrives, fails, result, setStyle } = await showMap("satellite");
    arrives("pictures");
    setOnline(false);
    for (let tile = 0; tile < 4; tile += 1) {
        fails("pictures");
    }
    expect(result.current).toMatchObject({ shown: "satellite", streetsMissing: true });
    setOnline(true);
    act(() => void window.dispatchEvent(new Event("online")));
    await waitFor(() => expect(result.current.streetsMissing).toBe(false));
    // All tiles are asked for again, not only the differences between two equal styles.
    expect(setStyle).toHaveBeenCalledTimes(2);
    expect(setStyle).toHaveBeenLastCalledWith(STYLES.satellite, expect.objectContaining({ diff: false }));
});
