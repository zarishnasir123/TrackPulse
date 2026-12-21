import type { StyleSpecification } from "maplibre-gl";
import { create } from "zustand";

import { config } from "@/services/env";

import { darkStyle } from "./styles/dark-style";
import { withOwnFonts } from "./styles/shared";
import { tuneSatellite, tuneStandard } from "./styles/tune-styles";

export type MapStyle = "standard" | "satellite" | "dark";

export const MAP_STYLES: Record<MapStyle, { label: string }> = {
    standard: { label: "Standard" },
    satellite: { label: "Satellite" },
    dark: { label: "Dark" },
};
export const MAP_STYLE_NAMES = Object.keys(MAP_STYLES) as MapStyle[];

const STORAGE_KEY = "trackpulse-map-style";
const TIMEOUT_MS = 12_000;

interface MapStyleState {
    /** What the user wants to see. It is independent of the light or dark theme of the app. */
    chosen: MapStyle;
    /** Styles that did not work since the page was opened. The choice itself is kept for the next visit. */
    broken: Partial<Record<MapStyle, true>>;
}

function savedStyle(): MapStyle {
    const saved = localStorage.getItem(STORAGE_KEY);
    return MAP_STYLE_NAMES.find((name) => name === saved) ?? "standard";
}

export const useMapStyle = create<MapStyleState>(() => ({ chosen: savedStyle(), broken: {} }));

/** The dark map is part of the app. The other two need the address of a style. */
export const isConfigured = (name: MapStyle) => name === "dark" || config.mapStyles[name] !== "";

/** The style that the maps show: the chosen one, or the standard map while that one does not work. */
export const styleInUse = ({ chosen, broken }: MapStyleState): MapStyle =>
    broken[chosen] || !isConfigured(chosen) ? "standard" : chosen;

export function chooseMapStyle(chosen: MapStyle) {
    localStorage.setItem(STORAGE_KEY, chosen);
    // Choosing a style again is also the way to try it again.
    useMapStyle.setState(({ broken }) => ({ chosen, broken: { ...broken, [chosen]: undefined } }));
}

export function markBroken(name: MapStyle) {
    useMapStyle.setState(({ broken }) => ({ broken: { ...broken, [name]: true } }));
}

const isStyle = (value: unknown): value is StyleSpecification => {
    const style = value as Partial<StyleSpecification> | null;
    return style?.version === 8 && Array.isArray(style.layers) && typeof style.sources === "object";
};

async function readStyle(name: MapStyle): Promise<StyleSpecification> {
    const address = config.mapStyles[name];
    if (name === "dark" && !address) {
        return darkStyle();
    }
    const response = await fetch(address, { credentials: "omit", signal: AbortSignal.timeout(TIMEOUT_MS) });
    const found: unknown = response.ok ? await response.json() : null;
    if (!isStyle(found)) {
        throw new Error(`There is no map style for "${name}" (status ${response.status}).`);
    }
    const style = withOwnFonts(found);
    return name === "standard" ? tuneStandard(style) : name === "satellite" ? tuneSatellite(style) : style;
}

const loaded = new Map<MapStyle, Promise<StyleSpecification>>();

/** Every style is loaded once and then used by all maps. After a failure the next call tries again. */
export function loadMapStyle(name: MapStyle): Promise<StyleSpecification> {
    let style = loaded.get(name);
    if (!style) {
        style = readStyle(name);
        loaded.set(name, style);
        style.catch(() => loaded.delete(name));
    }
    return style;
}
