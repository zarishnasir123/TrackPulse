import { Check } from "lucide-react";
import { type ComponentProps, useEffect, useEffectEvent, useRef } from "react";
import { useMap } from "react-map-gl/maplibre";

import { ConfirmDialog } from "@/components/shared/confirm-dialog";
import { BaseMap } from "@/features/map/base-map";
import { boundsOf, type Position } from "@/features/map/geometry";
import { MapControls } from "@/features/map/map-controls";
import { MyLocation } from "@/features/map/my-location";
import { RouteLine } from "@/features/map/route-line";
import { StopIcon } from "@/features/map/stop-icon";
import { StopMarker } from "@/features/map/stop-marker";
import { STOPS } from "@/features/map/stops";
import { FULLSCREEN, useFullscreen } from "@/features/map/use-fullscreen";
import { cn } from "@/lib/utils";
import { config } from "@/services/env";

import type { Camera, Stops } from "./use-stops";

const KINDS = ["pickup", "dropoff"] as const;

function MoveTo({ camera }: { camera: Camera | null }) {
    const { current: map } = useMap();
    const count = camera?.count;
    const move = useEffectEvent(() => {
        if (!map || !camera) {
            return;
        }
        const [point, second] = camera.points;
        if (second) {
            // The buttons at the top are in the way of a pin, so there is more room above.
            const low = map.getContainer().clientHeight < 420;
            map.fitBounds(boundsOf(camera.points), {
                padding: low ? { top: 80, right: 60, bottom: 30, left: 40 } : { top: 110, right: 80, bottom: 60, left: 60 }, maxZoom: camera.zoom, duration: 700,
            });
        } else if (point) {
            map.easeTo({ center: [point.lng, point.lat], zoom: Math.max(map.getZoom(), camera.zoom), duration: 700 });
        }
    });
    useEffect(() => move(), [map, count]);
    return null;
}

function StopButton({ kind, pressed, confirmed, ...props }: ComponentProps<"button"> & { kind: (typeof KINDS)[number]; pressed: boolean; confirmed: boolean }) {
    return (
        <button
            type="button" aria-pressed={pressed} {...props}
            className={cn(
                "flex h-9 items-center gap-2 px-3 text-xs font-medium transition-colors hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none focus-visible:ring-inset pointer-coarse:h-11",
                pressed ? "bg-accent text-accent-foreground" : "text-muted-foreground",
            )}
        >
            <StopIcon kind={kind} className="size-5" /> Set {STOPS[kind].label.toLowerCase()}
            {confirmed ? <Check className="size-3.5 text-success" aria-label="confirmed" /> : null}
        </button>
    );
}

/** The map of the order form. Clicks and drags only ever change a stop that is not confirmed yet. */
export function StopsMap({ stops, route }: { stops: Stops; route: Position[] | null }) {
    const [fullscreen, toggleFullscreen] = useFullscreen();
    const frame = useRef<HTMLDivElement>(null);

    useEffect(() => {
        // On a phone the map lies above the form, and may be out of sight when it is needed.
        if (stops.pointing > 0) {
            frame.current?.scrollIntoView({ behavior: "smooth", block: "nearest" });
        }
    }, [stops.pointing]);

    return (
        <div ref={frame} className={cn("relative order-1 h-[42dvh] shrink-0 lg:order-2 lg:h-auto lg:flex-1", fullscreen && cn(FULLSCREEN, "h-auto"))}>
            <BaseMap
                label="Choose the places on the map" cursor={stops.stops[stops.active].confirmed ? "grab" : "crosshair"}
                onClick={({ lngLat }) => stops.movePin(stops.active, { lng: lngLat.lng, lat: lngLat.lat })}
            >
                {route ? <RouteLine points={route} /> : null}
                {stops.device ? <MyLocation position={stops.device} /> : null}
                {KINDS.map((kind) => {
                    const { point, confirmed } = stops.stops[kind];
                    return point ? (
                        <StopMarker key={kind} kind={kind} point={point} onMove={confirmed ? undefined : (moved) => stops.movePin(kind, moved)} />
                    ) : null;
                })}
                <MoveTo camera={stops.camera} />
                <StopsControls stops={stops} fullscreen={fullscreen} onFullscreen={toggleFullscreen} />
            </BaseMap>
            <div className="absolute top-3 left-3 flex overflow-hidden rounded-md border bg-card shadow-sm" role="group" aria-label="A click on the map sets">
                {KINDS.map((kind) => {
                    const { confirmed } = stops.stops[kind];
                    const name = STOPS[kind].label.toLowerCase();
                    const pressed = stops.active === kind && !confirmed;
                    return confirmed ? (
                        <ConfirmDialog
                            key={kind} title={`Change the confirmed ${name}?`} confirmLabel={`Change the ${name}`}
                            onConfirm={async () => stops.change(kind)} trigger={<StopButton kind={kind} pressed={pressed} confirmed />}
                        >
                            You have confirmed this place already. It stays as it is until you choose another one and confirm it again.
                        </ConfirmDialog>
                    ) : <StopButton key={kind} kind={kind} pressed={pressed} confirmed={false} onClick={() => stops.activate(kind)} />;
                })}
            </div>
        </div>
    );
}

function StopsControls({ stops, ...fullscreen }: { stops: Stops; fullscreen: boolean; onFullscreen: () => void }) {
    const { current: map } = useMap();
    const hasStop = KINDS.some((kind) => stops.stops[kind].point);
    return (
        <MapControls
            {...fullscreen} onLocate={() => void stops.showDevice()} locating={stops.locating}
            onFit={() => (hasStop ? stops.lookAtStops() : map?.easeTo({ center: config.mapCenter, zoom: 12, duration: 600 }))}
        />
    );
}
