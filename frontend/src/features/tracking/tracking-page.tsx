import { ChevronDown, ChevronUp, MapPinOff, WifiOff } from "lucide-react";
import { useState } from "react";
import { Link, useParams } from "react-router";

import { ConnectionIndicator } from "@/components/shared/connection-indicator";
import { Notice } from "@/components/shared/notice";
import { NotFound } from "@/components/shared/page-crash";
import { ErrorState } from "@/components/shared/states";
import { DeliveryBadge } from "@/components/shared/status-badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { RiderLine } from "@/features/delivery/rider-line";
import { DELIVERY_STATUS } from "@/features/delivery/status";
import { StopsList } from "@/features/delivery/stops-list";
import { Timeline } from "@/features/delivery/timeline";
import { stopsOf } from "@/features/map/geometry";
import { FULLSCREEN, useFullscreen } from "@/features/map/use-fullscreen";
import { useOrder } from "@/features/orders/api";
import { CancelOrder } from "@/features/orders/cancel-order";
import { HandoverCode } from "@/features/orders/handover-code";
import { useNow } from "@/hooks/use-now";
import { cn } from "@/lib/utils";
import { ApiError } from "@/services/api-client";
import type { DeliveryStatus, Order } from "@/types/api";
import { formatDuration, formatExactTime } from "@/utils/format";

import { Arrival } from "./arrival";
import { TrackingMap } from "./tracking-map";
import { useLiveOrder } from "./use-live-order";
import type { RouteAhead } from "./use-route-ahead";
import type { Tracking } from "./use-tracking";

/** One message at a time: the most serious reason why the map may not show the truth. */
function Trouble({ status, tracking, ahead, stale }: { status: DeliveryStatus; tracking: Tracking; ahead: RouteAhead; stale: boolean }) {
    const { connection, position, riderId } = tracking;
    if (status === "DELIVERY_EXCEPTION") {
        return <Notice tone="danger" title="The rider reported a problem">A dispatcher decides how it goes on. You will see it here.</Notice>;
    }
    if (connection === "reconnecting") {
        return (
            <Notice tone="warning" icon={WifiOff} title="Connection lost">
                Trying again. {position ? "The map shows the last known position." : "The map updates as soon as it works."}
            </Notice>
        );
    }
    if (connection === "refused") {
        return <Notice tone="warning" icon={WifiOff} title="Live tracking is not available">Load the page again to try once more.</Notice>;
    }
    if (riderId !== null && !position && connection === "live") {
        return <Notice tone="info" icon={MapPinOff} title="Waiting for the first GPS position">The rider's phone has not reported where it is yet.</Notice>;
    }
    if (position && stale) {
        return (
            <Notice tone="warning" icon={MapPinOff} title="No current GPS signal">
                The last position is from {formatExactTime(position.recordedAt)}. The rider may be offline or without reception.
            </Notice>
        );
    }
    if (position && ahead.isError) {
        return <Notice tone="info">The remaining way can't be calculated right now. The position is live.</Notice>;
    }
    return null;
}

function Signal({ position, stale }: { position: NonNullable<Tracking["position"]>; stale: boolean }) {
    const seconds = Math.max(0, Math.round((useNow() - position.receivedAt) / 1000));
    return (
        <span className={stale ? "text-warning" : undefined}>
            GPS {seconds < 2 ? "just now" : `${formatDuration(seconds)} ago`}
        </span>
    );
}

function TrackOrder({ order }: { order: Order }) {
    const { delivery } = order;
    const [details, setDetails] = useState(false);
    const [fullscreen, toggleFullscreen] = useFullscreen();
    const { status, over, tracking, position, ahead, stale } = useLiveOrder(order);

    return (
        <div className={cn("flex h-full flex-col bg-background lg:flex-row", fullscreen && FULLSCREEN)}>
            <div className="relative min-h-0 flex-1">
                <TrackingMap
                    id={order.id} stops={stopsOf(order)} vehicle={delivery.assigned_rider?.vehicle_type} status={status}
                    position={position} glide={tracking.glide} ahead={ahead} stale={stale}
                    fullscreen={fullscreen} onFullscreen={toggleFullscreen}
                />
            </div>
            <aside aria-label="Details of the delivery" className={cn(
                "flex shrink-0 flex-col border-t bg-card shadow-lg lg:w-96 lg:border-t-0 lg:border-l lg:shadow-none",
                details ? "h-[68dvh] lg:h-auto" : "max-h-[52dvh] lg:max-h-none",
            )}>
                <button
                    type="button" onClick={() => setDetails(!details)} aria-expanded={details}
                    className="flex h-7 shrink-0 items-center justify-center text-muted-foreground lg:hidden"
                    aria-label={details ? "Show less" : "Show all details"}
                >
                    {details ? <ChevronDown className="size-5" /> : <ChevronUp className="size-5" />}
                </button>
                <div className="min-h-0 flex-1 space-y-4 overflow-y-auto px-4 pb-4 lg:pt-4">
                    <div className="space-y-2.5">
                        <div className="flex items-center justify-between gap-3">
                            <h1 className="text-base font-semibold">Order #{order.id}</h1>
                            {over ? null : <ConnectionIndicator state={tracking.connection} />}
                        </div>
                        <DeliveryBadge status={status} />
                        <p className="text-muted-foreground" role="status">{DELIVERY_STATUS[status].detail}</p>
                    </div>
                    {over ? null : <Arrival status={status} ahead={ahead} stale={stale} />}
                    {over ? null : <Trouble status={status} tracking={tracking} ahead={ahead} stale={stale} />}
                    {status === "ARRIVED_AT_DROPOFF" ? <HandoverCode deliveryId={delivery.id} /> : null}
                    {delivery.assigned_rider ? (
                        <div className="border-t pt-4">
                            <RiderLine rider={delivery.assigned_rider}>
                                {position ? <Signal position={position} stale={stale} /> : undefined}
                            </RiderLine>
                        </div>
                    ) : null}
                    <div className={cn("space-y-4", details ? undefined : "hidden lg:block")}>
                        <StopsList pickup={order.pickup_address} dropoff={order.dropoff_address} className="border-t pt-4" />
                        <div className="border-t pt-4"><Timeline steps={delivery.status_history ?? []} /></div>
                    </div>
                </div>
                <div className={cn("gap-2 border-t p-3", details ? "flex" : "hidden lg:flex")}>
                    <Button variant="outline" className="flex-1" asChild><Link to={`/customer/orders/${order.id}`}>Order details</Link></Button>
                    {delivery.can_cancel && !over ? <CancelOrder order={order} className="flex-1" /> : null}
                </div>
            </aside>
        </div>
    );
}

export function Component() {
    const id = Number(useParams().orderId);
    const { data: order, error, refetch } = useOrder(id);

    if (!(id > 0) || (error instanceof ApiError && error.status === 404)) {
        return <NotFound />;
    }
    if (!order) {
        return error ? <ErrorState error={error} onRetry={() => refetch()} className="py-24" /> : <Skeleton className="size-full rounded-none" />;
    }
    // A new order starts with nothing from the one before.
    return <TrackOrder key={order.id} order={order} />;
}
