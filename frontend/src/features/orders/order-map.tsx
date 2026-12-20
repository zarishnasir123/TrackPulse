import { BaseMap } from "@/features/map/base-map";
import { FitTo } from "@/features/map/fit";
import { stopsOf } from "@/features/map/geometry";
import { MapControls } from "@/features/map/map-controls";
import { RouteLine } from "@/features/map/route-line";
import { StopMarker } from "@/features/map/stop-marker";
import { useRoute } from "@/features/routing/api";
import type { Order } from "@/types/api";

type Route = Pick<Order, "id" | "pickup_latitude" | "pickup_longitude" | "dropoff_latitude" | "dropoff_longitude">;

/** Both stops and the road between them. */
export default function OrderMap({ order }: { order: Route }) {
    const { pickup, dropoff } = stopsOf(order);
    const route = useRoute(pickup, dropoff);
    return (
        <BaseMap label="Pickup and drop-off" cooperativeGestures>
            {route.data ? <RouteLine points={route.data.points} /> : null}
            <StopMarker kind="pickup" point={pickup} />
            <StopMarker kind="dropoff" point={dropoff} />
            <FitTo points={[pickup, dropoff]} when={order.id} />
            <MapControls />
        </BaseMap>
    );
}
