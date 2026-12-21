import { useState } from "react";

import { nextStop } from "@/features/delivery/status";
import { BaseMap } from "@/features/map/base-map";
import { FitTo } from "@/features/map/fit";
import { FollowCamera, type FollowedPosition } from "@/features/map/follow-camera";
import { boundsOf, type LngLat } from "@/features/map/geometry";
import type { Glide } from "@/features/map/glide";
import { MapControls } from "@/features/map/map-controls";
import { RiderMarker } from "@/features/map/rider-marker";
import { RouteLine } from "@/features/map/route-line";
import { StopMarker } from "@/features/map/stop-marker";
import { useRoute } from "@/features/routing/api";
import type { DeliveryStatus, VehicleType } from "@/types/api";

import { ProgressLine } from "./progress-line";
import type { RouteAhead } from "./use-route-ahead";

/** One moving rider, their way to the next stop, and both stops. For customers and for the rider. */
export function TrackingMap({
    id, stops: { pickup, dropoff }, vehicle, status, position, glide, ahead, stale, label = "Live map of the delivery", follow = false,
    embedded = false, fullscreen, onFullscreen,
}: {
    id: number;
    stops: { pickup: LngLat; dropoff: LngLat };
    vehicle?: VehicleType;
    status: DeliveryStatus;
    position: FollowedPosition | null;
    glide: Glide;
    ahead: RouteAhead;
    stale: boolean;
    label?: string;
    /** Start with the camera on the rider instead of the whole way. */
    follow?: boolean;
    /** Part of a page that scrolls, so a single finger or the wheel must not move the map. */
    embedded?: boolean;
    fullscreen?: boolean;
    onFullscreen?: () => void;
}) {
    const target = nextStop(status);
    const planned = useRoute(pickup, dropoff);
    const [following, setFollowing] = useState(follow);
    const [fits, setFits] = useState(0);
    // Show everything again when the rider appears and when they get a new target.
    const scene = `${id}-${position ? target : "waiting"}-${fits}`;
    const visible = !position ? [pickup, dropoff] : target === "dropoff" ? [position, dropoff]
        : target === "pickup" ? [position, pickup] : [position, pickup, dropoff];

    return (
        <BaseMap
            label={label}
            initialViewState={{ bounds: boundsOf([pickup, dropoff]), fitBoundsOptions: { padding: 40 } }}
            onDragStart={() => setFollowing(false)}
            cooperativeGestures={embedded}
        >
            {planned.data && target !== "dropoff" ? <RouteLine points={planned.data.points} planned /> : null}
            {position && ahead.points && ahead.measured ? <ProgressLine glide={glide} route={ahead.measured} points={ahead.points} /> : null}
            <StopMarker kind="pickup" point={pickup} faded={target === "dropoff"} />
            <StopMarker kind="dropoff" point={dropoff} />
            {position ? <RiderMarker glide={glide} vehicle={vehicle} stale={stale} label="Position of the rider" /> : null}
            {following && position ? null : <FitTo points={visible} when={scene} />}
            <FollowCamera position={position} following={following} />
            <MapControls
                onFit={() => {
                    setFollowing(false);
                    setFits(fits + 1);
                }}
                following={following}
                onFollow={position ? () => setFollowing(!following) : undefined}
                fullscreen={fullscreen}
                onFullscreen={onFullscreen}
            />
        </BaseMap>
    );
}
