const env = import.meta.env;

/**
 * Real satellite pictures, sharp enough to see single houses. Stadia Maps allows them without an
 * account, but only for local development. Everywhere else a provider has to be set up first.
 */
const LOCAL_SATELLITE = "https://tiles.stadiamaps.com/styles/alidade_satellite.json";
const isLocal = ["127.0.0.1", "localhost"].includes(window.location.hostname);

function numbers(value: string | undefined, fallback: number[]) {
    const parsed = (value ?? "").split(",").map(Number);
    return parsed.length === fallback.length && parsed.every(Number.isFinite) ? parsed : fallback;
}

/** Everything that can differ between installations. See .env.example for the meaning. */
export const config = {
    apiBaseUrl: env.VITE_API_BASE_URL ?? "",
    wsBaseUrl: env.VITE_WS_BASE_URL ?? "",
    mapStyles: {
        standard: env.VITE_MAP_STANDARD_STYLE_URL || "https://tiles.openfreemap.org/styles/liberty",
        satellite: env.VITE_MAP_SATELLITE_STYLE_URL || (isLocal ? LOCAL_SATELLITE : ""),
        /** Empty: the night map that is part of the app. */
        dark: env.VITE_MAP_DARK_STYLE_URL ?? "",
    },
    routingProvider: env.VITE_ROUTING_PROVIDER === "osrm" ? ("osrm" as const) : ("trackpulse" as const),
    osrmUrl: (env.VITE_OSRM_URL ?? "").replace(/\/$/, ""),
    geocoderUrl: (env.VITE_GEOCODER_URL ?? "").replace(/\/$/, ""),
    mapCenter: numbers(env.VITE_MAP_CENTER, [74.1936, 32.1752]) as [number, number],
    serviceArea: numbers(env.VITE_SERVICE_AREA_BBOX, [74.05, 32.05, 74.35, 32.3]) as [number, number, number, number],
    demoMode: env.VITE_DEMO_MODE === "true",
    /** How long a customer waits for their own position before they get another way to choose a place. */
    locationTimeoutMs: Math.max(3000, Number(env.VITE_GEOLOCATION_TIMEOUT_MS) || 15_000),
    gpsIntervalMs: Math.max(1000, Number(env.VITE_GPS_INTERVAL_MS) || 3000),
};
