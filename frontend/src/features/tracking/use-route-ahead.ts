import { useEffect, useState } from "react";

import type { LngLat } from "@/features/map/geometry";
import { useRoute } from "@/features/routing/api";

/** A rider this far from the calculated route has taken another way. */
const OFF_ROUTE_KM = 0.15;
const REROUTE_PAUSE_MS = 15_000;

/**
 * The road from a moving rider to their next stop, and how much of it is left.
 *
 * The route is asked for once and then only measured. A new one is needed when the rider has another
 * target or drives somewhere else.
 */
export function useRouteAhead(position: LngLat | null, target: LngLat | null, targetName: string | null) {
    const [start, setStart] = useState<{ lng: number; lat: number; targetName: string; at: number } | null>(null);
    const matches = start !== null && start.targetName === targetName;
    const route = useRoute(matches ? start : null, matches ? target : null);
    const { data, measured, isFetching } = route;
    const place = position && measured ? measured.locate(position) : null;
    const lost = place !== null && place.offKm > OFF_ROUTE_KM;

    useEffect(() => {
        if (!position || !targetName) {
            return;
        }
        if (!matches || (lost && !isFetching && Date.now() - start.at > REROUTE_PAUSE_MS)) {
            setStart({ lng: position.lng, lat: position.lat, targetName, at: Date.now() });
        }
    }, [position, targetName, matches, lost, isFetching, start]);

    if (!data || !measured || !place) {
        return { points: null, measured: null, remainingKm: null, remainingSeconds: null, isError: route.isError };
    }
    const share = measured.totalKm === 0 ? 0 : 1 - place.km / measured.totalKm;
    return {
        points: data.points,
        measured,
        remainingKm: data.distanceKm * share,
        remainingSeconds: data.durationSeconds * share,
        isError: false,
    };
}

export type RouteAhead = ReturnType<typeof useRouteAhead>;
