import { LocateFixed, type LucideIcon, Maximize2, Minimize2, Minus, Plus, Scan } from "lucide-react";
import { useMap } from "react-map-gl/maplibre";

import { cn } from "@/lib/utils";

function MapButton({ icon: Icon, label, onClick, pressed }: {
    icon: LucideIcon;
    label: string;
    onClick: () => void;
    pressed?: boolean;
}) {
    return (
        <button
            type="button"
            onClick={onClick}
            aria-label={label}
            aria-pressed={pressed}
            title={label}
            className={cn(
                "flex size-9 items-center justify-center text-foreground transition-colors hover:bg-accent focus-visible:bg-accent focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none focus-visible:ring-inset pointer-coarse:size-11",
                pressed && "bg-primary text-primary-foreground hover:bg-primary/90",
            )}
        >
            <Icon className="size-4.5" aria-hidden="true" />
        </button>
    );
}

/** Put it inside a map. Buttons without a handler are left out. */
export function MapControls({ onFit, following, onFollow, fullscreen, onFullscreen, className }: {
    onFit?: () => void;
    following?: boolean;
    onFollow?: () => void;
    fullscreen?: boolean;
    onFullscreen?: () => void;
    className?: string;
}) {
    const { current: map } = useMap();
    const group = "flex flex-col divide-y overflow-hidden rounded-md border bg-card shadow-sm";
    return (
        <div className={cn("absolute top-3 right-3 flex flex-col gap-2", className)}>
            {onFollow ? (
                <div className={group}>
                    <MapButton icon={LocateFixed} label={following ? "Stop following the rider" : "Follow the rider"} pressed={following} onClick={onFollow} />
                </div>
            ) : null}
            <div className={group}>
                {/* On a very low map there is no room. Two fingers or a double tap still zoom. */}
                <div className="flex flex-col divide-y [@container(max-height:260px)]:hidden">
                    <MapButton icon={Plus} label="Zoom in" onClick={() => map?.zoomIn()} />
                    <MapButton icon={Minus} label="Zoom out" onClick={() => map?.zoomOut()} />
                </div>
                {onFit ? <MapButton icon={Scan} label="Show everything" onClick={onFit} /> : null}
            </div>
            {onFullscreen ? (
                <div className={group}>
                    <MapButton icon={fullscreen ? Minimize2 : Maximize2} label={fullscreen ? "Leave full screen" : "Full screen"} onClick={onFullscreen} />
                </div>
            ) : null}
        </div>
    );
}
