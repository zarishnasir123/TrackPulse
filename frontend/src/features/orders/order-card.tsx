import { MapPinned } from "lucide-react";
import { Link } from "react-router";

import { DeliveryBadge } from "@/components/shared/status-badge";
import { Button } from "@/components/ui/button";
import { PhaseBar } from "@/features/delivery/phase-bar";
import { RiderLine } from "@/features/delivery/rider-line";
import { DELIVERY_STATUS } from "@/features/delivery/status";
import { StopsList } from "@/features/delivery/stops-list";
import type { Order } from "@/types/api";
import { formatMoment } from "@/utils/format";

export function OrderCard({ order }: { order: Order }) {
    const { delivery } = order;
    return (
        <article className="flex flex-col rounded-lg border bg-card shadow-xs" aria-label={`Order ${order.id}`}>
            <header className="flex items-center justify-between gap-3 border-b px-4 py-3">
                <div>
                    <h3 className="font-semibold">Order #{order.id}</h3>
                    <p className="text-xs text-muted-foreground">{formatMoment(order.created_at)}</p>
                </div>
                <DeliveryBadge status={delivery.status} />
            </header>
            <div className="flex-1 space-y-4 p-4">
                <PhaseBar delivery={delivery} />
                <StopsList pickup={order.pickup_address} dropoff={order.dropoff_address} clamp />
                {delivery.assigned_rider ? <RiderLine rider={delivery.assigned_rider} /> : (
                    <p className="text-muted-foreground">{DELIVERY_STATUS[delivery.status].detail}</p>
                )}
            </div>
            <footer className="flex gap-2 border-t p-3">
                <Button asChild size="sm" className="flex-1"><Link to={`/customer/orders/${order.id}/track`}><MapPinned /> Track live</Link></Button>
                <Button asChild size="sm" variant="outline" className="flex-1"><Link to={`/customer/orders/${order.id}`}>Details</Link></Button>
            </footer>
        </article>
    );
}
