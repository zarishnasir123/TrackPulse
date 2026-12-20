import { nextStop } from "@/features/delivery/status";
import { cn } from "@/lib/utils";
import type { DeliveryStatus } from "@/types/api";
import { formatDistance, formatDuration } from "@/utils/format";

import type { RouteAhead } from "./use-route-ahead";

const WAYS: Record<"pickup" | "dropoff" | "return", string> = {
    pickup: "to the pickup", dropoff: "to your destination", return: "back to the pickup",
};

/** How long and how far the rider still has to drive. Nothing once they have arrived. */
export function Arrival({ status, ahead, stale, own = false }: {
    status: DeliveryStatus;
    ahead: RouteAhead;
    stale: boolean;
    /** Shown to the rider, not to the customer. */
    own?: boolean;
}) {
    if (status === "ARRIVED_AT_PICKUP" || status === "ARRIVED_AT_DROPOFF" || ahead.remainingSeconds === null || ahead.remainingKm === null) {
        return null;
    }
    const way = status === "RETURN_REQUIRED" || status === "RETURNING" ? "return" : nextStop(status) === "pickup" ? "pickup" : "dropoff";
    return (
        <div className={cn("flex items-end justify-between gap-4", stale && "opacity-60")}>
            <div>
                <p className="text-xs text-muted-foreground">About</p>
                <p className="font-display text-3xl leading-9 font-semibold tabular-nums" data-testid="eta">
                    {formatDuration(Math.max(60, ahead.remainingSeconds))}
                </p>
            </div>
            <p className="pb-1 text-right text-muted-foreground">
                <span className="font-medium text-foreground tabular-nums" data-testid="distance-left">{formatDistance(ahead.remainingKm)}</span> {own && way === "dropoff" ? "to the destination" : WAYS[way]}
                <span className="block text-xs">Estimate by road, without traffic</span>
            </p>
        </div>
    );
}
