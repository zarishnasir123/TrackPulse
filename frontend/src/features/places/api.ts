import type { LngLat } from "@/features/map/geometry";
import { config } from "@/services/env";

export interface PlaceMatch extends LngLat {
    id: string;
    title: string;
    detail: string;
    address: string;
}

interface PhotonFeature {
    geometry: { coordinates: [number, number] };
    properties: Partial<Record<
        "osm_type" | "name" | "street" | "housenumber" | "locality" | "district" | "city" | "postcode", string
    >> & { osm_id?: number };
}

const LONGEST_ADDRESS = 255;

export const canSearchPlaces = config.geocoderUrl !== "";

function toMatch({ geometry, properties: p }: PhotonFeature): PlaceMatch {
    const street = [p.housenumber, p.street].filter(Boolean).join(" ");
    const parts = [...new Set([p.name, street, p.locality, p.district, p.city].filter((part): part is string => Boolean(part)))];
    const [title = "Unnamed place", ...rest] = parts;
    return {
        id: `${p.osm_type ?? ""}${p.osm_id ?? geometry.coordinates.join()}`,
        title,
        detail: rest.join(", "),
        address: parts.join(", ").slice(0, LONGEST_ADDRESS),
        lng: geometry.coordinates[0],
        lat: geometry.coordinates[1],
    };
}

async function ask(path: string, params: Record<string, string>, signal: AbortSignal) {
    const response = await fetch(`${config.geocoderUrl}${path}?${new URLSearchParams(params)}`, {
        signal, credentials: "omit", referrerPolicy: "strict-origin-when-cross-origin",
    });
    if (!response.ok) {
        throw new Error(`The address search answered ${response.status}.`);
    }
    return ((await response.json()) as { features: PhotonFeature[] }).features.map(toMatch);
}

/** Find places by name, only within the service area. */
export function searchPlaces(text: string, signal: AbortSignal) {
    return ask("/api/", {
        q: text, limit: "6", lang: "en", bbox: config.serviceArea.join(","),
        lat: String(config.mapCenter[1]), lon: String(config.mapCenter[0]),
    }, signal);
}

/** What is at a point of the map, or null if nothing has a name there. */
export async function placeAt({ lng, lat }: LngLat, signal: AbortSignal) {
    return (await ask("/reverse", { lat: lat.toFixed(6), lon: lng.toFixed(6), lang: "en", limit: "1" }, signal))[0] ?? null;
}
