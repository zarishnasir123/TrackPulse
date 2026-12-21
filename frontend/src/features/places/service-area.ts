import type { LngLat } from "@/features/map/geometry";
import { config } from "@/services/env";

/** Inside the box of the service area (VITE_SERVICE_AREA_BBOX). The backend knows the exact area. */
export function isInServiceArea({ lng, lat }: LngLat) {
    const [west, south, east, north] = config.serviceArea;
    return lng >= west && lng <= east && lat >= south && lat <= north;
}
