import { MapPinOff, RefreshCw, TriangleAlert } from "lucide-react";
import { setWorkerUrl, type StyleSpecification } from "maplibre-gl";
import workerUrl from "maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url";
import { type ReactNode, useRef, useState } from "react";
import { Map, type MapEvent, type MapProps } from "react-map-gl/maplibre";

import { EmptyState } from "@/components/shared/states";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { config } from "@/services/env";
import { useUi } from "@/stores/ui-store";

// The bundler moves MapLibre's files, so it has to be told where its worker is.
setWorkerUrl(workerUrl);

/** Without streets a route and its markers still say where things are, relative to each other. */
const plainStyle = (dark: boolean): StyleSpecification => ({
    version: 8,
    glyphs: "https://tiles.openfreemap.org/fonts/{fontstack}/{range}.pbf",
    sources: {},
    layers: [{ id: "background", type: "background", paint: { "background-color": dark ? "#111c30" : "#e9edf3" } }],
});

interface BaseMapProps extends Omit<MapProps, "mapStyle" | "children" | "onLoad" | "onError"> {
    label: string;
    children?: ReactNode;
    className?: string;
    onReady?: (event: MapEvent) => void;
    /** Own symbols, drawn when the map first needs them and again after every change of the theme. */
    images?: Record<string, () => ImageData>;
}

/** The street map of every page: theme, attribution, and what happens when it can't be loaded. */
export function BaseMap({ label, children, className, onReady, images, initialViewState, ...props }: BaseMapProps) {
    const dark = useUi((state) => state.dark);
    const [state, setState] = useState<"loading" | "ready" | "plain" | "unsupported">("loading");
    const styled = useRef(false);

    if (state === "unsupported") {
        return (
            <div className={cn("flex size-full items-center justify-center bg-muted", className)}>
                <EmptyState icon={MapPinOff} title="This browser can't show the map">
                    It needs WebGL, which is switched off or missing here. Everything else on this page works.
                </EmptyState>
            </div>
        );
    }
    return (
        <div className={cn("relative size-full overflow-hidden bg-muted [container-type:size]", className)} role="region" aria-label={label}>
            <Map
                initialViewState={initialViewState ?? { longitude: config.mapCenter[0], latitude: config.mapCenter[1], zoom: 12 }}
                mapStyle={state === "plain" ? plainStyle(dark) : config.mapStyles[dark ? "dark" : "light"]}
                attributionControl={{ compact: true }}
                dragRotate={false}
                pitchWithRotate={false}
                touchPitch={false}
                maxZoom={18}
                minZoom={3}
                {...props}
                onStyleData={({ target }) => {
                    if (!styled.current) {
                        styled.current = true;
                        // Some icons of the free styles do not exist. An empty one is better than a warning for each.
                        target.setMissingStyleImageResolver((id) => {
                            const own = images?.[id];
                            target.addImage(id, own ? own() : { width: 1, height: 1, data: new Uint8Array(4) }, { pixelRatio: own ? 2 : 1 });
                        });
                        // Show the map while its tiles are still arriving.
                        setState((current) => (current === "loading" ? "ready" : current));
                    }
                }}
                onLoad={(event) => {
                    event.target.touchZoomRotate.disableRotation();
                    if (event.target.getContainer().clientWidth < 500) {
                        // On a small map the credits would cover the streets. One tap on the button opens them.
                        event.target.getContainer().querySelector(".maplibregl-ctrl-attrib")?.classList.remove("maplibregl-compact-show");
                    }
                    onReady?.(event);
                }}
                onError={({ target }) => {
                    if (!target) {
                        setState("unsupported");
                    } else if (!styled.current) {
                        // The style itself is missing. Later errors are single tiles, which MapLibre asks for again.
                        setState("plain");
                    }
                }}
            >
                {children}
            </Map>
            {state === "loading" ? (
                <div className="pointer-events-none absolute inset-0 animate-pulse bg-muted" role="status" aria-label="Loading the map" />
            ) : null}
            {state === "plain" ? (
                <div role="status" className="absolute inset-x-3 top-3 mx-auto flex w-fit max-w-[calc(100%-6rem)] items-center gap-2 rounded-md border bg-card px-3 py-1.5 text-xs shadow-sm">
                    <TriangleAlert className="size-3.5 shrink-0 text-warning" aria-hidden="true" />
                    <span>The streets can't be loaded. Positions are still correct.</span>
                    <Button
                        variant="ghost" size="xs"
                        onClick={() => {
                            styled.current = false;
                            setState("ready");
                        }}
                    >
                        <RefreshCw /> Try again
                    </Button>
                </div>
            ) : null}
        </div>
    );
}
