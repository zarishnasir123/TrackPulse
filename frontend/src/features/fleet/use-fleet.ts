import { useEffect, useMemo, useState, useSyncExternalStore } from "react";

import { useLiveChannel } from "@/hooks/use-live-channel";
import { useNow } from "@/hooks/use-now";

import { Fleet, type TrackedRider } from "./fleet";
import { type Look, lookOf, type MarkerLook } from "./looks";

const STALE_AFTER_MS = 20_000;

export interface ShownRider extends TrackedRider {
    look: Look;
    /** What the marker shows: without a current position nobody knows where the rider is. */
    marker: MarkerLook;
    stale: boolean;
}

const isStale = ({ location, receivedAt }: TrackedRider, now = Date.now()) =>
    location === null || location.is_stale || now - receivedAt > STALE_AFTER_MS;

export function describeRider(rider: TrackedRider, now?: number): ShownRider {
    const look = lookOf(rider);
    const stale = isStale(rider, now);
    return { ...rider, look, stale, marker: stale ? "STALE" : look };
}

/** The live positions of all riders who are online or carry a delivery. */
export function useFleet() {
    const [fleet] = useState(() => new Fleet());
    const connection = useLiveChannel("/api/live/fleet/ticket/", (message) => fleet.accept(message));
    const list = useSyncExternalStore(fleet.subscribeList, fleet.getList);
    const now = useNow(5000);
    const riders = useMemo(() => list.map((rider) => describeRider(rider, now)), [list, now]);
    useEffect(() => () => fleet.stop(), [fleet]);
    return { fleet, riders, connection };
}
