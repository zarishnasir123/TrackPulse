import { useEffect, useEffectEvent, useRef } from "react";
import { useMap } from "react-map-gl/maplibre";

import type { LngLat } from "./geometry";

const APPROACH_MS = 800;

export interface FollowedPosition extends LngLat {
    /** Changes with every new position. */
    receivedAt: number;
    /** How long the marker takes to get there. */
    glideMs: number;
}

/**
 * Keeps the camera on a marker. It goes close once, and then only moves along: same start, same
 * time, same speed. So people can still zoom while they follow somebody.
 */
export function FollowCamera({ position, following, zoom = 15 }: { position: FollowedPosition | null; following: boolean; zoom?: number }) {
    const { current: map } = useMap();
    const thereAt = useRef<number | null>(null);
    const follow = useEffectEvent(() => {
        if (!map || !position) {
            return;
        }
        const now = performance.now();
        thereAt.current ??= now + APPROACH_MS;
        // The next position can arrive on the way there, and must not end the zoom halfway.
        const left = thereAt.current - now;
        map.easeTo({
            center: [position.lng, position.lat],
            ...(left > 0
                ? { duration: left, zoom: Math.max(map.getZoom(), zoom) }
                : { duration: position.glideMs, easing: (share: number) => share }),
        });
    });
    useEffect(() => {
        if (following) {
            follow();
        } else {
            thereAt.current = null;
        }
    }, [position?.receivedAt, following, map]);
    return null;
}
