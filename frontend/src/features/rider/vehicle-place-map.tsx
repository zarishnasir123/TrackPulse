import { useEffect, useEffectEvent } from "react";
import { Marker, useMap } from "react-map-gl/maplibre";

import { BaseMap } from "@/features/map/base-map";
import type { LngLat } from "@/features/map/geometry";
import { MapControls } from "@/features/map/map-controls";
import { type DevicePosition, MyLocation } from "@/features/map/my-location";
import { VEHICLE_ICONS } from "@/features/map/vehicles";
import { config } from "@/services/env";
import type { VehicleType } from "@/types/api";

/** Goes to the place whenever the number grows, for example after an address was chosen. */
function FlyTo({ point, flights }: { point: LngLat | null; flights: number }) {
    const { current: map } = useMap();
    const fly = useEffectEvent(() => {
        if (map && point) {
            map.easeTo({ center: [point.lng, point.lat], zoom: Math.max(map.getZoom(), 15), duration: 600 });
        }
    });
    useEffect(() => {
        if (flights > 0) {
            fly();
        }
    }, [map, flights]);
    return null;
}

/** The map of the vehicle's place: a click or a drag puts the vehicle there. */
export default function VehiclePlaceMap({ point, device, vehicle = "", flights, onPick, onRecenter }: {
    point: LngLat | null;
    /** The device's own reading, with its accuracy circle. */
    device: DevicePosition | null;
    vehicle?: VehicleType;
    flights: number;
    onPick: (point: LngLat) => void;
    onRecenter: () => void;
}) {
    const Icon = VEHICLE_ICONS[vehicle];
    const [lng, lat] = point ? [point.lng, point.lat] : config.mapCenter;
    return (
        <BaseMap
            label="Where the simulated vehicle stands. Click to put it somewhere else."
            cursor="crosshair"
            initialViewState={{ longitude: lng, latitude: lat, zoom: point ? 14 : 12 }}
            onClick={({ lngLat }) => onPick({ lng: lngLat.lng, lat: lngLat.lat })}
        >
            {device ? <MyLocation position={device} /> : null}
            {point ? (
                <Marker
                    longitude={point.lng} latitude={point.lat} anchor="center" draggable
                    // Above the dot of the device, which may appear later at the same place.
                    style={{ zIndex: 1 }}
                    onDragEnd={({ lngLat }) => onPick({ lng: lngLat.lng, lat: lngLat.lat })}
                >
                    <span
                        role="img" aria-label="Simulated vehicle. Drag to move it."
                        className="flex size-10 cursor-grab items-center justify-center rounded-full border-[3px] border-marker-ring bg-rider text-rider-foreground shadow-[0_2px_6px_rgb(0_0_0/0.45)] active:cursor-grabbing"
                    >
                        <Icon className="size-4.5" aria-hidden="true" />
                    </span>
                </Marker>
            ) : null}
            <FlyTo point={point} flights={flights} />
            <MapControls onFit={point ? onRecenter : undefined} />
        </BaseMap>
    );
}
