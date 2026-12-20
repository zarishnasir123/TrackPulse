import { useEffect, useEffectEvent, useRef, useState } from "react";
import { useMap } from "react-map-gl/maplibre";

import { nextStop } from "@/features/delivery/status";
import { BaseMap } from "@/features/map/base-map";
import { FitTo } from "@/features/map/fit";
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

const FOLLOW_ZOOM = 15;

interface ShownPosition extends LngLat {
    receivedAt: number;
    glideMs: number;
}

/** Moves the camera together with the marker: same start, same time, same speed. */
function FollowCamera({ position, following }: { position: ShownPosition | null; following: boolean }) {
    const { current: map } = useMap();
    const close = useRef(false);
    const follow = useEffectEvent(() => {
        if (!map || !position) {
            return;
        }
        // First go to the rider, then move along with them.
        map.easeTo({
            center: [position.lng, position.lat],
            ...(close.current
                ? { duration: position.glideMs, easing: (share: number) => share }
                : { duration: 700, zoom: Math.max(map.getZoom(), FOLLOW_ZOOM) }),
        });
        close.current = true;
    });
    useEffect(() => {
        if (following) {
            follow();
        } else {
            close.current = false;
        }
    }, [position?.receivedAt, following, map]);
    return null;
}

/** One moving rider, their way to the next stop, and both stops. For customers and for the rider. */
export function TrackingMap({
    id, stops: { pickup, dropoff }, vehicle, status, position, glide, ahead, stale, label = "Live map of the delivery", follow = false,
    embedded = false, fullscreen, onFullscreen,
}: {
    id: number;
    stops: { pickup: LngLat; dropoff: LngLat };
    vehicle?: VehicleType;
    status: DeliveryStatus;
    position: ShownPosition | null;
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
            <FollowCamera position={position} following={following && position !== null} />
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
