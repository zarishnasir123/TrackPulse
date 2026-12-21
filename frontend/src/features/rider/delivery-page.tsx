import { Truck } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router";

import { EmptyState, ErrorState } from "@/components/shared/states";
import { DeliveryBadge } from "@/components/shared/status-badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { nextStop } from "@/features/delivery/status";
import { StopsList } from "@/features/delivery/stops-list";
import { stopsOf } from "@/features/map/geometry";
import { StopIcon } from "@/features/map/stop-icon";
import { FULLSCREEN, useFullscreen } from "@/features/map/use-fullscreen";
import { Arrival } from "@/features/tracking/arrival";
import { TrackingMap } from "@/features/tracking/tracking-map";
import { useRouteAhead } from "@/features/tracking/use-route-ahead";
import { cn } from "@/lib/utils";
import type { RiderDelivery } from "@/types/api";

import { useActiveDelivery, useRider } from "./api";
import { NextStep } from "./delivery-steps";
import { GoOnlineButtons } from "./go-online-buttons";
import { type GpsSource, startGps, useGps } from "./gps/gps";
import { GpsProblemNotice, GpsStatus, SimulatorControls, SourceBadge } from "./gps-panel";
import { ReportProblem } from "./report-problem";
import { useOwnPosition } from "./use-own-position";

function ActiveDelivery({ delivery }: { delivery: RiderDelivery }) {
    const { data: rider } = useRider();
    const source = useGps((state) => state.source);
    const [starting, setStarting] = useState(false);
    const [fullscreen, toggleFullscreen] = useFullscreen();
    const { glide, position } = useOwnPosition();
    const stops = stopsOf(delivery);
    const target = nextStop(delivery.status);
    const ahead = useRouteAhead(position, target && stops[target], target);
    const last = rider?.latest_location;

    const start = async (kind: GpsSource) => {
        setStarting(true);
        const from = last ? { lng: Number(last.longitude), lat: Number(last.latitude) } : null;
        // The panel shows the problem, if there is one.
        await startGps(kind, from).catch(() => {});
        setStarting(false);
    };

    return (
        <div className={cn("flex h-full flex-col bg-background lg:flex-row", fullscreen && FULLSCREEN)}>
            <div className="relative min-h-0 flex-1">
                <TrackingMap
                    id={delivery.id} stops={stops} vehicle={rider?.vehicle_type} status={delivery.status} position={position}
                    glide={glide} ahead={ahead} stale={false} label="Map of your way" follow
                    fullscreen={fullscreen} onFullscreen={toggleFullscreen}
                />
            </div>
            <aside aria-label="Next step" className="flex max-h-[58dvh] shrink-0 flex-col border-t bg-card shadow-lg lg:max-h-none lg:w-96 lg:border-t-0 lg:border-l lg:shadow-none">
                <div className="min-h-0 flex-1 space-y-4 overflow-y-auto p-4">
                    <div className="flex items-center justify-between gap-3">
                        <h1 className="text-base font-semibold">Order #{delivery.order_id}</h1>
                        <DeliveryBadge status={delivery.status} />
                    </div>
                    {target ? (
                        <div className="flex items-start gap-3">
                            <StopIcon kind={target} className="size-9 [&_svg]:size-4.5" />
                            <div className="min-w-0">
                                <p className="text-xs text-muted-foreground">
                                    {target === "dropoff" ? "Deliver to" : delivery.picked_up_at ? "Bring it back to" : "Pick up at"}
                                </p>
                                <p className="text-base leading-6 font-semibold break-words">
                                    {target === "dropoff" ? delivery.dropoff_address : delivery.pickup_address}
                                </p>
                            </div>
                        </div>
                    ) : null}
                    <Arrival status={delivery.status} ahead={ahead} stale={false} own />
                    {delivery.delivery_instructions ? (
                        <p className="rounded-md bg-muted/70 px-3 py-2">
                            <span className="block text-xs text-muted-foreground">Instructions</span>
                            {delivery.delivery_instructions}
                        </p>
                    ) : null}
                    <div className="space-y-3 border-t pt-4">
                        <div className="flex flex-wrap items-center justify-between gap-2"><GpsStatus /><SourceBadge /></div>
                        <GpsProblemNotice />
                        {source ? <SimulatorControls /> : <GoOnlineButtons online busy={starting} onStart={(kind) => void start(kind)} />}
                    </div>
                    <StopsList pickup={delivery.pickup_address} dropoff={delivery.dropoff_address} className="border-t pt-4" />
                    {delivery.available_actions.includes("report-exception") ? <ReportProblem delivery={delivery} /> : null}
                </div>
                <div className="border-t p-4"><NextStep delivery={delivery} /></div>
            </aside>
        </div>
    );
}

export function Component() {
    const { data: delivery, error, refetch } = useActiveDelivery();
    if (delivery) {
        return <ActiveDelivery key={delivery.id} delivery={delivery} />;
    }
    if (error) {
        return <ErrorState error={error} onRetry={() => refetch()} className="py-24" />;
    }
    if (delivery === undefined) {
        return <Skeleton className="size-full rounded-none" />;
    }
    return (
        <EmptyState
            page icon={Truck} title="You have no delivery right now" className="py-24"
            action={<Button asChild variant="outline"><Link to="/rider">Back to today</Link></Button>}
        >
            When you accept an offer, its route and its next step appear here.
        </EmptyState>
    );
}
