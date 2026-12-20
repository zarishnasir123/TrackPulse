import type { ExpressionSpecification } from "maplibre-gl";
import { useId, useMemo } from "react";
import { Layer, Source } from "react-map-gl/maplibre";

import { useUi } from "@/stores/ui-store";

import type { Position } from "./geometry";

const COLORS = {
    light: { ahead: "#0a7783", passed: "#93a1b5", casing: "#ffffff", planned: "#56637a" },
    dark: { ahead: "#3cc5c3", passed: "#4d5f7d", casing: "#0b1322", planned: "#97a5bc" },
};

const WIDTH: ExpressionSpecification = ["interpolate", ["linear"], ["zoom"], 10, 3, 14, 5, 18, 9];
const CASING_WIDTH: ExpressionSpecification = ["interpolate", ["linear"], ["zoom"], 10, 5, 14, 9, 18, 15];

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
    const colors = COLORS[useUi((state) => (state.dark ? "dark" : "light"))];
    const data = useMemo(
        () => ({ type: "Feature" as const, properties: {}, geometry: { type: "LineString" as const, coordinates: points } }),
        [points],
    );
    const layout = { "line-cap": "round", "line-join": "round" } as const;

    if (planned) {
        return (
            <Source id={id} type="geojson" data={data}>
                <Layer
                    id={`${id}-planned`} type="line" layout={layout} beforeId={beforeId}
                    paint={{ "line-color": colors.planned, "line-width": 2.5, "line-dasharray": [0.5, 2] }}
                />
            </Source>
        );
    }
    return (
        <Source id={id} type="geojson" data={data} lineMetrics>
            <Layer id={`${id}-casing`} type="line" layout={layout} beforeId={beforeId} paint={{ "line-color": colors.casing, "line-width": CASING_WIDTH }} />
            <Layer
                id={`${id}-line`} type="line" layout={layout} beforeId={beforeId}
                paint={{
                    "line-width": WIDTH,
                    // Only this one value changes while the rider moves. The line itself stays in the GPU.
                    "line-gradient": ["step", ["line-progress"], colors.passed, Math.min(1, Math.max(0.0001, progress)), colors.ahead],
                }}
            />
        </Source>
    );
}
