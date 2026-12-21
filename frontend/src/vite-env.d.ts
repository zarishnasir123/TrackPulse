/// <reference types="vite/client" />

interface ImportMetaEnv {
    readonly VITE_API_BASE_URL?: string;
    readonly VITE_WS_BASE_URL?: string;
    readonly VITE_MAP_STANDARD_STYLE_URL?: string;
    readonly VITE_MAP_SATELLITE_STYLE_URL?: string;
    readonly VITE_MAP_DARK_STYLE_URL?: string;
    readonly VITE_ROUTING_PROVIDER?: string;
    readonly VITE_OSRM_URL?: string;
    readonly VITE_GEOCODER_URL?: string;
    readonly VITE_MAP_CENTER?: string;
    readonly VITE_SERVICE_AREA_BBOX?: string;
    readonly VITE_DEMO_MODE?: string;
    readonly VITE_GPS_INTERVAL_MS?: string;
    readonly VITE_GEOLOCATION_TIMEOUT_MS?: string;
}

declare module "@fontsource-variable/inter";
declare module "@fontsource-variable/manrope";
