import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useMemo } from "react";

import { type LngLat, MeasuredRoute, type Position, toPosition } from "@/features/map/geometry";
import { ApiError, http } from "@/services/api-client";
import { config } from "@/services/env";
import { keys } from "@/services/query-keys";
import type { RouteResponse } from "@/types/api";

export interface RoadRoute {
    distanceKm: number;
    durationSeconds: number;
    points: Position[];
}

// Django loads the road network with the first request after a start, which takes a while.
const ROUTE_TIMEOUT_MS = 40_000;

/** Ask TrackPulse's own router. It knows the roads of the service area, and only those. */
async function askTrackPulse(from: LngLat, to: LngLat, signal: AbortSignal): Promise<RoadRoute> {
    const { data } = await http.post<RouteResponse>("/api/routes/preview/", {
        origin_latitude: from.lat.toFixed(6),
        origin_longitude: from.lng.toFixed(6),
        destination_latitude: to.lat.toFixed(6),
        destination_longitude: to.lng.toFixed(6),
    }, { signal, timeout: ROUTE_TIMEOUT_MS });
    return {
        distanceKm: data.distance_km,
        durationSeconds: data.estimated_duration_seconds,
        points: withEnds(data.route_geometry?.coordinates ?? [], from, to),
    };
}

/** Ask a self-hosted OSRM. It is another server, so it never gets the user's token or cookies. */
async function askOsrm(from: LngLat, to: LngLat, signal: AbortSignal): Promise<RoadRoute> {
    const way = [from, to].map(({ lng, lat }) => `${lng.toFixed(6)},${lat.toFixed(6)}`).join(";");
    const response = await fetch(
        `${config.osrmUrl}/route/v1/driving/${way}?overview=full&geometries=geojson`, { signal, credentials: "omit" },
    ).catch((error: unknown) => {
        if (signal.aborted) {
            throw error;
        }
        throw new ApiError(0, "routing_unavailable", "Routes are unavailable right now.");
    });
    if (!response.ok && response.status !== 400) {
        throw new ApiError(response.status, "routing_unavailable", "Routes are unavailable right now.");
    }
    const { routes } = (await response.json()) as {
        routes?: { distance: number; duration: number; geometry: { coordinates: Position[] } }[];
    };
    const route = routes?.[0];
    if (!route) {
        throw new ApiError(422, "route_not_found", "A drivable route could not be found.");
    }
    return {
        distanceKm: route.distance / 1000, durationSeconds: route.duration, points: withEnds(route.geometry.coordinates, from, to),
    };
}

/** A route starts and ends on a road. Add the few metres to the real places. */
function withEnds(points: Position[], from: LngLat, to: LngLat): Position[] {
    return [toPosition(from), ...points, toPosition(to)];
}

export const fetchRoute = (from: LngLat, to: LngLat, signal: AbortSignal) =>
    (config.routingProvider === "osrm" && config.osrmUrl ? askOsrm : askTrackPulse)(from, to, signal);

const place = ({ lng, lat }: LngLat) => `${lng.toFixed(5)},${lat.toFixed(5)}`;

/** The road route between two places. Roads do not change, so the same question is asked only once. */
export function useRoute(from: LngLat | null, to: LngLat | null, { keepPrevious = false } = {}) {
    const query = useQuery({
        queryKey: from && to ? keys.route(place(from), place(to)) : keys.route("", ""),
        queryFn: ({ signal }) => fetchRoute(from!, to!, signal),
        enabled: Boolean(from && to),
        staleTime: Infinity,
        gcTime: 30 * 60_000,
        placeholderData: keepPrevious ? keepPreviousData : undefined,
    });
    const { data } = query;
    const measured = useMemo(() => (data ? new MeasuredRoute(data.points) : null), [data]);
    return { ...query, measured };
}
