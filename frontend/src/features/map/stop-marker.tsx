import { Marker } from "react-map-gl/maplibre";

import { cn } from "@/lib/utils";

import type { LngLat } from "./geometry";
import { type StopKind, STOPS } from "./stops";

export function StopMarker({ kind, point, onMove, faded = false }: {
    kind: StopKind;
    point: LngLat;
    /** Makes the marker draggable. */
    onMove?: (point: LngLat) => void;
    faded?: boolean;
}) {
    const { label, icon: Icon, style, tip } = STOPS[kind];
    return (
        <Marker
            longitude={point.lng}
            latitude={point.lat}
            anchor="bottom"
            draggable={Boolean(onMove)}
            onDragEnd={({ lngLat }) => onMove?.({ lng: lngLat.lng, lat: lngLat.lat })}
        >
            <div
                role="img"
                aria-label={onMove ? `${label}. Drag to move it.` : label}
                className={cn("flex flex-col items-center drop-shadow-md", onMove && "cursor-grab active:cursor-grabbing", faded && "opacity-60")}
            >
                <span className={cn("flex size-8 items-center justify-center rounded-full border-2 border-white dark:border-sidebar", style)}>
                    <Icon className="size-4" aria-hidden="true" />
                </span>
                <span className={cn("-mt-px h-0 w-0 border-x-[5px] border-t-[7px] border-x-transparent", tip)} />
            </div>
        </Marker>
    );
}
