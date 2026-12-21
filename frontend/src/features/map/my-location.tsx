import { circle } from "@turf/turf";
import { useMemo } from "react";
import { Layer, Marker, Source } from "react-map-gl/maplibre";

import type { LngLat } from "./geometry";

/** Below this radius the dot itself already covers the circle. */
const SMALLEST_CIRCLE_M = 15;

export interface DevicePosition extends LngLat {
    /** Radius in metres in which the device really is. */
    accuracy: number;
}

/** Where this device is, and how sure it is about that. */
export function MyLocation({ position }: { position: DevicePosition }) {
    const { lng, lat, accuracy } = position;
    const area = useMemo(() => circle([lng, lat], accuracy / 1000, { steps: 64 }), [lng, lat, accuracy]);
    return (
        <>
            {accuracy > SMALLEST_CIRCLE_M ? (
                <Source id="my-location" type="geojson" data={area}>
                    <Layer id="my-location-area" type="fill" paint={{ "fill-color": "#2f7bf0", "fill-opacity": 0.16 }} />
                    <Layer id="my-location-edge" type="line" paint={{ "line-color": "#2f7bf0", "line-width": 1.5, "line-opacity": 0.8 }} />
                </Source>
            ) : null}
            <Marker longitude={lng} latitude={lat} anchor="center">
                <span role="img" aria-label={`Your location, accurate to about ${Math.round(accuracy)} metres`} className="relative flex size-5 items-center justify-center">
                    <span className="absolute inset-0 animate-ping rounded-full bg-[#2f7bf0]/40 [animation-duration:2.4s]" />
                    <span className="relative size-4 rounded-full border-[3px] border-white bg-[#2f7bf0] shadow-md" />
                </span>
            </Marker>
        </>
    );
}
