import type { LayerSpecification, StyleSpecification } from "maplibre-gl";

import { GROUND } from "./shared";

const isShieldLength = (value: unknown): value is ["get", "ref_length"] =>
    Array.isArray(value) && value.length === 2 && value[0] === "get" && value[1] === "ref_length";

/** Not every road has a number. The free styles compare its length anyway, and MapLibre warns each time. */
function withoutNulls(value: unknown): unknown {
    if (isShieldLength(value)) {
        return ["coalesce", value, 99];
    }
    return Array.isArray(value) ? value.map(withoutNulls) : value;
}

type Changes = Record<string, Record<string, unknown>>;

/** Change paint values by the ID of the layer. A layer that a new version of the style lost is left out. */
function repaint(style: StyleSpecification, changes: Changes): StyleSpecification {
    return {
        ...style,
        layers: style.layers.map((layer) => {
            const filtered = "filter" in layer && layer.filter ? { ...layer, filter: withoutNulls(layer.filter) } : layer;
            const paint = changes[layer.id];
            return (paint ? { ...filtered, paint: { ...layer.paint, ...paint } } : filtered) as LayerSpecification;
        }),
    };
}

/** OpenFreeMap's "Liberty" with clearer small streets: a quieter ground and darker edges. */
export const tuneStandard = (style: StyleSpecification) => repaint(style, {
    background: { "background-color": GROUND.standard },
    landuse_residential: { "fill-color": "#ebe6dc", "fill-opacity": 0.7 },
    road_minor_casing: { "line-color": "#c5bdae" },
    road_service_track_casing: { "line-color": "#cfc8ba" },
    road_secondary_tertiary_casing: { "line-color": "#d9a441" },
    park: { "fill-color": "#cfe8c0", "fill-opacity": 0.9 },
});

/** Satellite pictures of cities are dark. A little more light brings out roofs and streets. */
export function tuneSatellite(style: StyleSpecification): StyleSpecification {
    const { layers, ...rest } = repaint(style, Object.fromEntries(
        style.layers.filter((layer) => layer.type === "raster").map((layer) => [layer.id, {
            "raster-brightness-min": 0.04, "raster-brightness-max": 1, "raster-contrast": 0.08, "raster-saturation": 0.12,
        }]),
    ));
    // Names and routes arrive before the pictures, and their light colours need a dark ground until then.
    const ground: LayerSpecification = { id: "background", type: "background", paint: { "background-color": GROUND.satellite } };
    return { ...rest, layers: [ground, ...layers.filter((layer) => layer.type !== "background")] };
}
