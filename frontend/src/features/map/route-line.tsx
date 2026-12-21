import type { ExpressionSpecification } from "maplibre-gl";
import { useId, useMemo } from "react";
import { Layer, Source } from "react-map-gl/maplibre";

import type { Position } from "./geometry";
import { useMapLook, useShownMapStyle } from "./map-look";

const WIDTH: ExpressionSpecification = ["interpolate", ["linear"], ["zoom"], 10, 4, 14, 6, 18, 11];
const CASING_WIDTH: ExpressionSpecification = ["interpolate", ["linear"], ["zoom"], 10, 7, 14, 10.5, 18, 17];

/** A road route. With a progress from 0 to 1 the part behind the rider turns grey. */
export function RouteLine({ points, progress = 0, planned = false, beforeId }: {
    points: Position[];
    progress?: number;
    /** A thin dashed line for a way that nobody is driving at the moment. */
    planned?: boolean;
    /** The layer that has to stay on top of the line. */
    beforeId?: string;
}) {
    const id = useId();
    const look = useMapLook();
    const shown = useShownMapStyle();
    const data = useMemo(
        () => ({ type: "Feature" as const, properties: {}, geometry: { type: "LineString" as const, coordinates: points } }),
        [points],
    );
    const layout = { "line-cap": "round", "line-join": "round" } as const;

    if (planned) {
        return (
            <Source id={id} type="geojson" data={data}>
                <Layer
                    id={`${id}-planned-casing`} type="line" layout={layout} beforeId={beforeId}
                    paint={{ "line-color": look.casing, "line-width": 5.5, "line-opacity": 0.75 }}
                />
                <Layer
                    id={`${id}-planned`} type="line" layout={layout} beforeId={beforeId}
                    paint={{ "line-color": look.planned, "line-width": 2.5, "line-dasharray": [0.5, 2] }}
                />
            </Source>
        );
    }
    return (
        <Source id={id} type="geojson" data={data} lineMetrics>
            <Layer id={`${id}-casing`} type="line" layout={layout} beforeId={beforeId} paint={{ "line-color": look.casing, "line-width": CASING_WIDTH }} />
            <Layer
                id={`${id}-line`} type="line" layout={layout} beforeId={beforeId}
                paint={{
                    "line-width": WIDTH,
                    // Only this one value changes while the rider moves. The line itself stays in the GPU.
                    "line-gradient": ["step", ["line-progress"], look.passed, Math.min(1, Math.max(0.0001, progress)), look.ahead],
                }}
            />
            <Layer
                id={`${id}-arrows`} type="symbol" minzoom={12.5} beforeId={beforeId}
                layout={{
                    "symbol-placement": "line", "symbol-spacing": 90, "icon-image": `route-arrow-${shown}`, "icon-rotation-alignment": "map",
                    "icon-size": ["interpolate", ["linear"], ["zoom"], 12.5, 0.65, 16, 1], "icon-allow-overlap": true, "icon-ignore-placement": true,
                }}
            />
        </Source>
    );
}
