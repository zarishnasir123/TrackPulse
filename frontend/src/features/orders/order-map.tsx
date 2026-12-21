import { useState } from "react";

import { BaseMap } from "@/features/map/base-map";
import { FitTo } from "@/features/map/fit";
import { stopsOf } from "@/features/map/geometry";
import { MapControls } from "@/features/map/map-controls";
import { RouteLine } from "@/features/map/route-line";
import { StopMarker } from "@/features/map/stop-marker";
import { FULLSCREEN, useFullscreen } from "@/features/map/use-fullscreen";
import { useRoute } from "@/features/routing/api";
import { cn } from "@/lib/utils";
import type { Order } from "@/types/api";

type Route = Pick<Order, "id" | "pickup_latitude" | "pickup_longitude" | "dropoff_latitude" | "dropoff_longitude">;

/** Both stops and the road between them. */
export default function OrderMap({ order }: { order: Route }) {
    const { pickup, dropoff } = stopsOf(order);
    const route = useRoute(pickup, dropoff);
    const [fits, setFits] = useState(0);
    const [fullscreen, toggleFullscreen] = useFullscreen();
    return (
        <div className={cn("size-full", fullscreen && cn(FULLSCREEN, "size-auto"))}>
            <BaseMap label="Pickup and drop-off" cooperativeGestures={!fullscreen}>
                {route.data ? <RouteLine points={route.data.points} /> : null}
                <StopMarker kind="pickup" point={pickup} />
                <StopMarker kind="dropoff" point={dropoff} />
                <FitTo points={[pickup, dropoff]} when={`${order.id}-${fits}`} />
                <MapControls onFit={() => setFits(fits + 1)} fullscreen={fullscreen} onFullscreen={toggleFullscreen} />
            </BaseMap>
        </div>
    );
}
