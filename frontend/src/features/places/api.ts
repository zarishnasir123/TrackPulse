import { kilometresBetween, type LngLat } from "@/features/map/geometry";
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
        "osm_type" | "type" | "name" | "street" | "housenumber" | "locality" | "district" | "city" | "postcode", string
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

async function ask(path: string, params: Record<string, string>, signal: AbortSignal): Promise<PhotonFeature[]> {
    const response = await fetch(`${config.geocoderUrl}${path}?${new URLSearchParams(params)}`, {
        signal, credentials: "omit", referrerPolicy: "strict-origin-when-cross-origin",
    });
    if (!response.ok) {
        throw new Error(`The address search answered ${response.status}.`);
    }
    return ((await response.json()) as { features: PhotonFeature[] }).features;
}

/** Find places by name, only within the service area. */
export async function searchPlaces(text: string, signal: AbortSignal) {
    const places = await ask("/api/", {
        q: text, limit: "6", lang: "en", bbox: config.serviceArea.join(","),
        lat: String(config.mapCenter[1]), lon: String(config.mapCenter[0]),
    }, signal);
    return places.map(toMatch);
}

/** Further away than this, a building is a landmark nearby and not the address itself. */
const NEXT_DOOR_KM = 0.05;

export interface FoundAddress {
    text: string;
    /** Only the district or the town is known, which is not enough for a rider. */
    rough: boolean;
}

/** What is at a point of the map, or null if nothing has a name there. */
export async function addressAt(point: LngLat, signal: AbortSignal): Promise<FoundAddress | null> {
    const [feature] = await ask("/reverse", { lat: point.lat.toFixed(6), lon: point.lng.toFixed(6), lang: "en", limit: "1" }, signal);
    if (!feature) {
        return null;
    }
    const match = toMatch(feature);
    if (!match.address) {
        return null;
    }
    const isNearby = feature.properties.type === "house" && kilometresBetween(point, match) > NEXT_DOOR_KM;
    return {
        text: isNearby ? `Near ${match.address}`.slice(0, LONGEST_ADDRESS) : match.address,
        rough: !["house", "street"].includes(feature.properties.type ?? ""),
    };
}
