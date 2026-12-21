import { Focus, LoaderCircle, LocateFixed, type LucideIcon, Maximize2, Minimize2, Minus, Navigation, Plus } from "lucide-react";
import { useMap } from "react-map-gl/maplibre";

import { cn } from "@/lib/utils";

import { mapButton } from "./map-button";
import { MapStylePicker } from "./map-style-picker";

function MapButton({ icon: Icon, label, onClick, pressed, busy = false }: {
    icon: LucideIcon;
    label: string;
    onClick: () => void;
    pressed?: boolean;
    busy?: boolean;
}) {
    return (
        <button type="button" onClick={onClick} aria-label={label} aria-pressed={pressed} aria-busy={busy || undefined} disabled={busy} title={label} className={mapButton(pressed)}>
            {busy ? <LoaderCircle className="size-4.5 animate-spin" aria-hidden="true" /> : <Icon className="size-4.5" aria-hidden="true" />}
        </button>
    );
}

const GROUP = "flex flex-col divide-y overflow-hidden rounded-md border bg-card shadow-sm low-map:flex-row low-map:divide-x low-map:divide-y-0";

/** Put it inside a map. Buttons without a handler are left out, the map types are always there. */
export function MapControls({ onFit, following, onFollow, onLocate, locating, fullscreen, onFullscreen, className }: {
    onFit?: () => void;
    following?: boolean;
    onFollow?: () => void;
    /** Shows where this device is. It asks for the position only then. */
    onLocate?: () => void;
    locating?: boolean;
    fullscreen?: boolean;
    onFullscreen?: () => void;
    className?: string;
}) {
    const { current: map } = useMap();
    const hasView = Boolean(onFollow || onLocate || onFit || onFullscreen);
    return (
        <div className={cn("absolute top-3 right-3 flex flex-col items-end gap-2 low-map:flex-row", className)}>
            <div className={GROUP}><MapStylePicker /></div>
            {/* Two fingers or a double tap still zoom when there is no room for these two. */}
            <div className={cn(GROUP, "small-map:hidden")}>
                <MapButton icon={Plus} label="Zoom in" onClick={() => map?.zoomIn()} />
                <MapButton icon={Minus} label="Zoom out" onClick={() => map?.zoomOut()} />
            </div>
            {hasView ? (
                <div className={GROUP}>
                    {onFollow ? <MapButton icon={Navigation} label={following ? "Stop following the rider" : "Follow the rider"} pressed={following} onClick={onFollow} /> : null}
                    {onLocate ? <MapButton icon={LocateFixed} label="Show my location" busy={locating} onClick={onLocate} /> : null}
                    {onFit ? <MapButton icon={Focus} label="Recenter the map" onClick={onFit} /> : null}
                    {onFullscreen ? <MapButton icon={fullscreen ? Minimize2 : Maximize2} label={fullscreen ? "Leave full screen" : "Full screen"} onClick={onFullscreen} /> : null}
                </div>
            ) : null}
        </div>
    );
}
