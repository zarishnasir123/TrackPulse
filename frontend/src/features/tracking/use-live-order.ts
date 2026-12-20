import { useEffect } from "react";

import { queryClient } from "@/app/query-client";
import { FINISHED_STATUSES, nextStop } from "@/features/delivery/status";
import { stopsOf } from "@/features/map/geometry";
import { useNow } from "@/hooks/use-now";
import { keys } from "@/services/query-keys";
import type { Order } from "@/types/api";

import { useRouteAhead } from "./use-route-ahead";
import { useTracking } from "./use-tracking";

/** Riders report every three seconds. After this time without news something is wrong. */
const STALE_AFTER_MS = 20_000;

/** An order with everything that is live about it. The channel is closed as soon as the delivery is over. */
export function useLiveOrder(order: Order) {
    const { delivery } = order;
    const finished = FINISHED_STATUSES.has(delivery.status);
    const tracking = useTracking(finished ? null : delivery.id);
    const { riderId } = tracking;
    // The channel is ahead of the order, until the order says that everything is over. Then the
    // channel is closed, and its last message may be from before the end.
    const status = finished ? delivery.status : (tracking.status ?? delivery.status);
    const over = FINISHED_STATUSES.has(status);
    // Where the rider goes after the delivery is none of the customer's business.
    const position = over ? null : tracking.position;
    const target = nextStop(status);
    const ahead = useRouteAhead(position, target && stopsOf(order)[target], target && `${delivery.assigned_rider_id}-${target}`);
    const now = useNow(5000);
    const stale = position !== null && (position.outdated || now - position.receivedAt > STALE_AFTER_MS);

    useEffect(() => {
        // The live channel is faster than the order. Load the steps and the rider that belong to it.
        if (tracking.status !== null && (status !== delivery.status || (!over && riderId !== delivery.assigned_rider_id))) {
            void queryClient.invalidateQueries({ queryKey: keys.orders });
        }
    }, [tracking.status, status, over, delivery.status, riderId, delivery.assigned_rider_id]);

    return { status, over, tracking, position, ahead, stale };
}
