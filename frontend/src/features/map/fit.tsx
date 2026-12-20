import type { PaddingOptions } from "maplibre-gl";
import { useEffect, useEffectEvent } from "react";
import { useMap } from "react-map-gl/maplibre";

import { boundsOf, type LngLat } from "./geometry";

/** Shows all points whenever the key changes, for example when another order is opened. */
export function FitTo({ points, when, padding = 64, maxZoom = 15.5 }: {
    points: LngLat[];
    when: string | number;
    padding?: number | PaddingOptions;
    maxZoom?: number;
}) {
    const { current: map } = useMap();
    const fit = useEffectEvent(() => {
        if (map && points.length > 0) {
            // A low map has no room for wide margins. With too much of it nothing would happen at all.
            const { clientWidth, clientHeight } = map.getContainer();
            const margin = typeof padding === "number" ? Math.min(padding, Math.min(clientWidth, clientHeight) / 5) : padding;
            map.fitBounds(boundsOf(points), { padding: margin, maxZoom, duration: 600 });
        }
    });
    useEffect(() => fit(), [map, when]);
    return null;
}
