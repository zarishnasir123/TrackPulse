import { useRef, useState } from "react";

import { Glide } from "@/features/map/glide";
import { useLiveChannel } from "@/hooks/use-live-channel";
import type { LiveMessage } from "@/services/live-messages";
import type { DeliveryStatus } from "@/types/api";

export interface TrackedPosition {
    lng: number;
    lat: number;
    recordedAt: string;
    /** When it reached this browser, by this browser's clock. */
    receivedAt: number;
    /** How long the marker takes to get there. */
    glideMs: number;
    /** The server itself already calls it old. */
    outdated: boolean;
}

interface Tracked {
    status: DeliveryStatus | null;
    riderId: number | null;
    position: TrackedPosition | null;
}

const NOTHING: Tracked = { status: null, riderId: null, position: null };

/**
 * Follow the rider of one delivery. Every position comes from the server: the first one with the
 * snapshot, the later ones as updates. Nothing here makes one up.
 */
export function useTracking(deliveryId: number | null) {
    const [glide] = useState(() => new Glide());
    const [tracked, setTracked] = useState<Tracked>(NOTHING);
    const newest = useRef(-1);
    const rider = useRef<number | null>(null);

    const accept = (message: Extract<LiveMessage, { type: "tracking.snapshot" | "location.update" }>) => {
        if (message.rider_id !== rider.current) {
            // Another rider took over. The way between the two is nothing that anybody drove.
            rider.current = message.rider_id;
            newest.current = -1;
            glide.reset();
            setTracked({ ...NOTHING, riderId: message.rider_id, status: message.status });
        }
        const location = message.type === "location.update" ? message : message.location;
        const status = message.status;
        if (!location) {
            // The server knows no position any more. Keep the last one on the map, but say that it is old.
            setTracked((current) => ({
                ...current, status: status ?? current.status, position: current.position && { ...current.position, outdated: true },
            }));
            return;
        }
        const outdated = "is_stale" in location && location.is_stale === true;
        // Messages can arrive twice or in the wrong order. The sequence only grows for a rider.
        const isNew = location.sequence > newest.current;
        let glideMs = 0;
        if (isNew) {
            newest.current = location.sequence;
            glideMs = glide.moveTo({ lng: location.longitude, lat: location.latitude });
        }
        setTracked((current) => ({
            ...current,
            status: status ?? current.status,
            position: isNew ? {
                lng: location.longitude, lat: location.latitude, recordedAt: location.recorded_at, receivedAt: Date.now(), glideMs, outdated,
            } : current.position && location.sequence === newest.current ? { ...current.position, outdated } : current.position,
        }));
    };

    const connection = useLiveChannel(deliveryId === null ? null : `/api/live/deliveries/${deliveryId}/ticket/`, (message) => {
        if (message.type === "tracking.ended") {
            setTracked((current) => ({ ...current, status: message.status }));
        } else if (message.type === "tracking.snapshot" || message.type === "location.update") {
            accept(message);
        }
    });

    return { ...tracked, connection, glide };
}

export type Tracking = ReturnType<typeof useTracking>;
