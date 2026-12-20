const env = import.meta.env;

function numbers(value: string | undefined, fallback: number[]) {
    const parsed = (value ?? "").split(",").map(Number);
    return parsed.length === fallback.length && parsed.every(Number.isFinite) ? parsed : fallback;
}

/** Everything that can differ between installations. See .env.example for the meaning. */
export const config = {
    apiBaseUrl: env.VITE_API_BASE_URL ?? "",
    wsBaseUrl: env.VITE_WS_BASE_URL ?? "",
    mapStyles: {
        light: env.VITE_MAP_STYLE_LIGHT || "https://tiles.openfreemap.org/styles/positron",
        dark: env.VITE_MAP_STYLE_DARK || "https://tiles.openfreemap.org/styles/dark",
    },
    routingProvider: env.VITE_ROUTING_PROVIDER === "osrm" ? ("osrm" as const) : ("trackpulse" as const),
    osrmUrl: (env.VITE_OSRM_URL ?? "").replace(/\/$/, ""),
    geocoderUrl: (env.VITE_GEOCODER_URL ?? "").replace(/\/$/, ""),
    mapCenter: numbers(env.VITE_MAP_CENTER, [74.1936, 32.1752]) as [number, number],
    serviceArea: numbers(env.VITE_SERVICE_AREA_BBOX, [74.05, 32.05, 74.35, 32.3]) as [number, number, number, number],
    demoMode: env.VITE_DEMO_MODE === "true",
    gpsIntervalMs: Math.max(1000, Number(env.VITE_GPS_INTERVAL_MS) || 3000),
};
