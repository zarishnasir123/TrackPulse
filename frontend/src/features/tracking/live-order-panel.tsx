import { MapPinned } from "lucide-react";
import { Link } from "react-router";

import { ConnectionIndicator } from "@/components/shared/connection-indicator";
import { DeliveryBadge } from "@/components/shared/status-badge";
import { Button } from "@/components/ui/button";
import { PhaseBar } from "@/features/delivery/phase-bar";
import { RiderLine } from "@/features/delivery/rider-line";
import { DELIVERY_STATUS } from "@/features/delivery/status";
import { StopsList } from "@/features/delivery/stops-list";
import { stopsOf } from "@/features/map/geometry";
import type { Order } from "@/types/api";

import { Arrival } from "./arrival";
import { TrackingMap } from "./tracking-map";
import { useLiveOrder } from "./use-live-order";

/** The delivery that matters most right now, with its live map, for the overview. */
export default function LiveOrderPanel({ order }: { order: Order }) {
    const { status, tracking, position, ahead, stale } = useLiveOrder(order);
    const { delivery } = order;
    return (
        <article className="grid overflow-hidden rounded-lg border bg-card shadow-xs lg:grid-cols-[22rem_minmax(0,1fr)]" aria-label={`Order ${order.id}`}>
            <div className="order-2 flex flex-col gap-4 p-4 lg:order-1">
                <div className="flex items-center justify-between gap-3">
                    <h3 className="font-semibold">Order #{order.id}</h3>
                    <ConnectionIndicator state={tracking.connection} />
                </div>
                <div className="space-y-1.5">
                    <DeliveryBadge status={status} />
                    <p className="text-muted-foreground">{DELIVERY_STATUS[status].detail}</p>
                </div>
                <Arrival status={status} ahead={ahead} stale={stale} />
                <PhaseBar delivery={{ ...delivery, status }} />
                <StopsList pickup={order.pickup_address} dropoff={order.dropoff_address} clamp />
                {delivery.assigned_rider ? <RiderLine rider={delivery.assigned_rider} /> : null}
                <div className="mt-auto flex gap-2">
                    <Button asChild size="sm" className="flex-1"><Link to={`/customer/orders/${order.id}/track`}><MapPinned /> Track live</Link></Button>
                    <Button asChild size="sm" variant="outline" className="flex-1"><Link to={`/customer/orders/${order.id}`}>Details</Link></Button>
                </div>
            </div>
            <div className="order-1 h-60 lg:order-2 lg:h-auto lg:min-h-96">
                <TrackingMap
                    id={order.id} stops={stopsOf(order)} vehicle={delivery.assigned_rider?.vehicle_type} status={status}
                    position={position} glide={tracking.glide} ahead={ahead} stale={stale} embedded
                />
            </div>
        </article>
    );
}
