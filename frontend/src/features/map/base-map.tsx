import { MapPinOff, RefreshCw, TriangleAlert, X } from "lucide-react";
import { type Map as MapLibreMap, setWorkerUrl, type StyleSpecification } from "maplibre-gl";
import workerUrl from "maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url";
import { type ReactNode, useEffect, useState } from "react";
import { Map, type MapProps } from "react-map-gl/maplibre";

import { EmptyState } from "@/components/shared/states";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { config } from "@/services/env";

import { MapLookContext } from "./map-look";
import { chooseMapStyle, isConfigured, MAP_STYLES, type MapStyle, styleInUse, useMapStyle } from "./map-styles";
import { ROUTE_IMAGES } from "./route-images";
import { GLYPHS, GROUND } from "./styles/shared";
import { useBaseStyle } from "./use-base-style";

// The bundler moves MapLibre's files, so it has to be told where its worker is.
setWorkerUrl(workerUrl);

const SMALL_MAP_PX = 500;
const CREDITS_MS = 6000;

/**
 * Every map starts with this. So markers and routes appear at once, and without any streets they
 * still say where things are, relative to each other.
 */
const emptyStyle = (name: MapStyle): StyleSpecification => ({
    version: 8,
    glyphs: GLYPHS,
    sources: {},
    layers: [{ id: "background", type: "background", paint: { "background-color": GROUND[name] } }],
});

interface BaseMapProps extends Omit<MapProps, "mapStyle" | "children" | "onLoad" | "onError" | "onStyleData"> {
    label: string;
    children?: ReactNode;
    className?: string;
    /** Own symbols, drawn when the map first needs them and again after a change of the style. */
    images?: Record<string, () => ImageData>;
}

/** The map of every page: the chosen style, the credits, and what happens when it can't be loaded. */
export function BaseMap({ label, children, className, images, initialViewState, cooperativeGestures = false, ...props }: BaseMapProps) {
    const [start] = useState(() => emptyStyle(styleInUse(useMapStyle.getState())));
    const [map, setMap] = useState<MapLibreMap | null>(null);
    const [supported, setSupported] = useState(true);
    const { shown, wanted, streetsMissing, retry } = useBaseStyle(map);
    const chosen = useMapStyle((state) => state.chosen);
    const replaced = chosen !== wanted;

    useEffect(() => {
        const container = map?.getContainer();
        if (!container || !shown || container.clientWidth >= SMALL_MAP_PX) {
            return;
        }
        // On a small map the credits cover the streets. After a while they wait behind their button.
        const timer = setTimeout(() => container.querySelector(".maplibregl-ctrl-attrib")?.classList.remove("maplibregl-compact-show"), CREDITS_MS);
        return () => clearTimeout(timer);
    }, [map, shown]);

    useEffect(() => {
        // A map that covers the whole screen is free to move with one finger again.
        const gestures = map?.cooperativeGestures;
        if (gestures && gestures.isEnabled() !== Boolean(cooperativeGestures)) {
            gestures[cooperativeGestures ? "enable" : "disable"]();
        }
    }, [map, cooperativeGestures]);

    if (!supported) {
        return (
            <div className={cn("flex size-full items-center justify-center bg-muted", className)}>
                <EmptyState icon={MapPinOff} title="This browser can't show the map">
                    It needs WebGL, which is switched off or missing here. Everything else on this page works.
                </EmptyState>
            </div>
        );
    }
    return (
        <MapLookContext value={shown ?? wanted}>
            <div
                className={cn("relative size-full overflow-hidden bg-muted [container-type:size]", className)}
                role="region" aria-label={label} data-map-look={shown ?? wanted} aria-busy={shown === null && !streetsMissing}
            >
                <Map
                    cooperativeGestures={cooperativeGestures}
                    initialViewState={initialViewState ?? { longitude: config.mapCenter[0], latitude: config.mapCenter[1], zoom: 12 }}
                    mapStyle={start}
                    attributionControl={{ compact: true }}
                    dragRotate={false}
                    pitchWithRotate={false}
                    touchPitch={false}
                    maxZoom={19}
                    minZoom={3}
                    {...props}
                    onStyleData={({ target }) => {
                        if (target === map) {
                            return;
                        }
                        // Some icons of the free styles do not exist. An empty one is better than a warning for each.
                        target.setMissingStyleImageResolver((id) => {
                            const draw = images?.[id] ?? ROUTE_IMAGES[id];
                            target.addImage(id, draw ? draw() : { width: 1, height: 1, data: new Uint8Array(4) }, { pixelRatio: draw ? 2 : 1 });
                        });
                        setMap(target);
                    }}
                    onLoad={({ target }) => target.touchZoomRotate.disableRotation()}
                    onError={({ target }) => {
                        // Without a map the browser has no WebGL. All other errors belong to the style or to tiles.
                        if (!target) {
                            setSupported(false);
                        }
                    }}
                >
                    {children}
                </Map>
                {streetsMissing || replaced ? (
                    <div
                        role="status"
                        // On a narrow map it stays next to the buttons, which reach almost to the bottom.
                        className="absolute inset-x-3 bottom-10 mx-auto flex w-fit items-center gap-2 rounded-md border bg-card py-1 pr-1 pl-3 text-xs shadow-sm [@container(max-width:480px)]:right-17 [@container(max-width:480px)]:ml-0"
                    >
                        <TriangleAlert className="size-3.5 shrink-0 text-warning" aria-hidden="true" />
                        <span>
                            {streetsMissing
                                ? "The streets can't be loaded. Positions are still correct."
                                : `The ${MAP_STYLES[chosen].label.toLowerCase()} map is not available. This is the standard map.`}
                        </span>
                        {streetsMissing || isConfigured(chosen) ? <Button variant="ghost" size="xs" onClick={retry}><RefreshCw /> Try again</Button> : null}
                        {replaced ? <Button variant="ghost" size="icon-xs" aria-label="Keep the standard map" title="Keep the standard map" onClick={() => chooseMapStyle("standard")}><X /></Button> : null}
                    </div>
                ) : null}
            </div>
        </MapLookContext>
    );
}
