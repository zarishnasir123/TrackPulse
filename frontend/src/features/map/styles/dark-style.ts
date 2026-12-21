import type { ExpressionSpecification, FilterSpecification, LayerSpecification, StyleSpecification } from "maplibre-gl";

import { GLYPHS, GROUND } from "./shared";

/**
 * TrackPulse's own night map. The ready-made dark styles are either almost black or hide the streets.
 *
 * It draws the same free vector tiles as the standard map (OpenFreeMap, OpenMapTiles schema). The
 * more important a road is, the brighter it gets, and land, water, parks and buildings differ in
 * hue and not only in lightness.
 */
const LAND = GROUND.dark;
const COLORS = {
    residential: "#142441",
    works: "#17283f",
    park: "#15393c",
    water: "#0f5063",
    building: "#1d3052",
    buildingEdge: "#2b4370",
    casing: "#0a1426",
    path: "#4a6190",
    minor: "#4c6595",
    medium: "#7e98c8",
    major: "#b3c5e6",
    motorway: "#e4ecfa",
    rail: "#4d5f85",
    border: "#7083ab",
};

const SOURCE = "openmaptiles";
const REGULAR = ["Noto Sans Regular"];
const BOLD = ["Noto Sans Bold"];

/** English and the local name below each other, as in the standard map. */
const NAME: ExpressionSpecification = [
    "case", ["has", "name:nonlatin"], ["concat", ["get", "name:latin"], "\n", ["get", "name:nonlatin"]],
    ["coalesce", ["get", "name_en"], ["get", "name"], ""],
];
const NAME_IN_ONE_LINE: ExpressionSpecification = [
    "case", ["has", "name:nonlatin"], ["concat", ["get", "name:latin"], "  ", ["get", "name:nonlatin"]],
    ["coalesce", ["get", "name_en"], ["get", "name"], ""],
];

const isClass = (...classes: string[]): FilterSpecification => ["match", ["get", "class"], classes, true, false];

const grow = (...stops: number[]): ExpressionSpecification =>
    ["interpolate", ["exponential", 1.4], ["zoom"], ...stops] as unknown as ExpressionSpecification;

interface Road {
    id: string;
    classes: string[];
    color: string;
    minzoom: number;
    /** Zoom and width in turns. */
    width: number[];
}

// From the least to the most important, so that big roads are drawn over small ones.
const ROADS: Road[] = [
    { id: "service", classes: ["service", "track"], color: "#3b5280", minzoom: 14, width: [14, 0.8, 16, 2.5, 18, 7] },
    { id: "minor", classes: ["minor"], color: COLORS.minor, minzoom: 12, width: [12, 0.5, 14, 1.8, 16, 5, 18, 14] },
    { id: "medium", classes: ["secondary", "tertiary"], color: COLORS.medium, minzoom: 9, width: [9, 0.5, 12, 1.5, 14, 3, 16, 8, 18, 20] },
    { id: "major", classes: ["primary", "trunk"], color: COLORS.major, minzoom: 6, width: [6, 0.5, 10, 1.2, 12, 2.2, 14, 4, 16, 10, 18, 24] },
    { id: "motorway", classes: ["motorway"], color: COLORS.motorway, minzoom: 4, width: [4, 0.5, 10, 1.6, 12, 2.6, 14, 4.5, 16, 11, 18, 26] },
];

function fill(id: string, layer: string, color: string, filter?: FilterSpecification, extra: Partial<LayerSpecification> = {}): LayerSpecification {
    return {
        id, type: "fill", source: SOURCE, "source-layer": layer, ...(filter ? { filter } : {}), paint: { "fill-color": color }, ...extra,
    } as LayerSpecification;
}

function roadLayers(): LayerSpecification[] {
    const layout = { "line-cap": "round", "line-join": "round" } as const;
    const widen = (width: number[]) => width.map((value, index) => (index % 2 === 0 ? value : value + (width[index - 1]! >= 14 ? 2 : 1)));
    return [
        ...ROADS.map(({ id, classes, minzoom, width }): LayerSpecification => ({
            id: `road-${id}-casing`, type: "line", source: SOURCE, "source-layer": "transportation", minzoom: Math.max(minzoom, 11),
            filter: isClass(...classes), layout, paint: { "line-color": COLORS.casing, "line-width": grow(...widen(width)) },
        })),
        {
            id: "road-path", type: "line", source: SOURCE, "source-layer": "transportation", minzoom: 15, filter: isClass("path"),
            paint: { "line-color": COLORS.path, "line-width": grow(15, 0.8, 18, 2.5), "line-dasharray": [2, 1.5] },
        },
        ...ROADS.map(({ id, classes, color, minzoom, width }): LayerSpecification => ({
            id: `road-${id}`, type: "line", source: SOURCE, "source-layer": "transportation", minzoom, filter: isClass(...classes), layout,
            paint: { "line-color": color, "line-width": grow(...width), "line-opacity": ["match", ["get", "brunnel"], "tunnel", 0.5, 1] },
        })),
        {
            id: "rail", type: "line", source: SOURCE, "source-layer": "transportation", minzoom: 11, filter: isClass("rail", "transit"),
            paint: { "line-color": COLORS.rail, "line-width": grow(11, 0.8, 16, 2.2), "line-dasharray": [4, 2.5] },
        },
    ];
}

const halo = { "text-halo-color": LAND, "text-halo-width": 1.6, "text-halo-blur": 0.3 } as const;

function placeLabel(id: string, classes: string[], color: string, size: ExpressionSpecification, extra: object, zooms: object): LayerSpecification {
    return {
        id, type: "symbol", source: SOURCE, "source-layer": "place", filter: isClass(...classes), ...zooms,
        layout: { "text-field": NAME, "text-font": REGULAR, "text-size": size, "text-max-width": 8, "symbol-sort-key": ["coalesce", ["get", "rank"], 99], ...extra },
        paint: { "text-color": color, ...halo },
    } as LayerSpecification;
}

export function darkStyle(): StyleSpecification {
    return {
        version: 8,
        name: "TrackPulse Dark",
        glyphs: GLYPHS,
        sources: { [SOURCE]: { type: "vector", url: "https://tiles.openfreemap.org/planet" } },
        layers: [
            { id: "background", type: "background", paint: { "background-color": LAND } },
            fill("residential", "landuse", COLORS.residential, isClass("residential", "suburb", "neighbourhood")),
            fill("works", "landuse", COLORS.works, isClass("industrial", "commercial", "retail", "railway", "school", "university", "college", "hospital")),
            fill("green", "landcover", COLORS.park, isClass("grass", "wood", "wetland"), { paint: { "fill-color": COLORS.park, "fill-opacity": 0.75 } }),
            fill("park", "park", COLORS.park),
            fill("pitch", "landuse", "#1a4443", isClass("pitch", "playground", "stadium", "cemetery", "zoo")),
            fill("water", "water", COLORS.water),
            {
                id: "waterway", type: "line", source: SOURCE, "source-layer": "waterway", minzoom: 9,
                paint: { "line-color": COLORS.water, "line-width": grow(9, 0.8, 14, 2.5, 18, 9) },
            },
            fill("building", "building", COLORS.building, undefined, {
                minzoom: 13.5, paint: { "fill-color": COLORS.building, "fill-outline-color": COLORS.buildingEdge, "fill-opacity": ["interpolate", ["linear"], ["zoom"], 13.5, 0, 14.5, 1] },
            }),
            ...roadLayers(),
            {
                id: "border", type: "line", source: SOURCE, "source-layer": "boundary",
                filter: ["all", ["<=", ["get", "admin_level"], 4], ["!=", ["get", "maritime"], 1]],
                paint: { "line-color": COLORS.border, "line-width": ["match", ["get", "admin_level"], 2, 1.6, 0.8], "line-dasharray": [4, 2] },
            },
            {
                id: "water-name", type: "symbol", source: SOURCE, "source-layer": "waterway", minzoom: 13,
                layout: { "symbol-placement": "line", "text-field": NAME_IN_ONE_LINE, "text-font": ["Noto Sans Italic"], "text-size": 11, "symbol-spacing": 350 },
                paint: { "text-color": "#8fd0dc", ...halo },
            },
            {
                id: "road-name", type: "symbol", source: SOURCE, "source-layer": "transportation_name", minzoom: 12.5,
                filter: ["!", ["match", ["get", "class"], ["path", "track", "service", "rail"], true, false]],
                layout: {
                    "symbol-placement": "line", "text-field": NAME_IN_ONE_LINE, "text-font": REGULAR, "text-size": ["interpolate", ["linear"], ["zoom"], 12.5, 11, 16, 13.5],
                    "text-rotation-alignment": "map", "symbol-spacing": 300, "text-letter-spacing": 0.02,
                },
                paint: { "text-color": "#e3eaf8", ...halo, "text-halo-width": 2 },
            },
            {
                id: "road-number", type: "symbol", source: SOURCE, "source-layer": "transportation_name", minzoom: 9,
                filter: ["all", ["has", "ref"], isClass("motorway", "trunk", "primary")] as FilterSpecification,
                layout: { "symbol-placement": "line", "text-field": ["get", "ref"], "text-font": BOLD, "text-size": 10.5, "symbol-spacing": 420, "text-rotation-alignment": "viewport" },
                paint: { "text-color": "#f5cd79", ...halo, "text-halo-width": 2.2 },
            },
            {
                id: "poi", type: "symbol", source: SOURCE, "source-layer": "poi", minzoom: 15,
                filter: ["all", ["has", "name"], ["<=", ["coalesce", ["get", "rank"], 99], ["step", ["zoom"], 8, 16, 18, 17, 40]]] as unknown as FilterSpecification,
                layout: { "text-field": NAME, "text-font": REGULAR, "text-size": 11, "text-max-width": 8, "text-padding": 6, "symbol-sort-key": ["coalesce", ["get", "rank"], 99] },
                paint: { "text-color": "#a9c6d8", ...halo },
            },
            placeLabel("suburb", ["suburb", "neighbourhood", "quarter"], "#b9c8e6", ["interpolate", ["linear"], ["zoom"], 12, 10.5, 15, 13],
                { "text-transform": "uppercase", "text-letter-spacing": 0.08 }, { minzoom: 12, maxzoom: 16.5 }),
            placeLabel("village", ["village", "hamlet"], "#d5dff2", ["interpolate", ["linear"], ["zoom"], 10, 10.5, 14, 14], {}, { minzoom: 10 }),
            placeLabel("town", ["town"], "#edf2fb", ["interpolate", ["linear"], ["zoom"], 7, 11, 13, 16], {}, { minzoom: 7 }),
            placeLabel("city", ["city"], "#ffffff", ["interpolate", ["linear"], ["zoom"], 5, 12, 12, 20], { "text-font": BOLD }, { minzoom: 4, maxzoom: 15 }),
            placeLabel("country", ["country", "state"], "#c4d1ea", ["interpolate", ["linear"], ["zoom"], 3, 11, 7, 15], { "text-letter-spacing": 0.06 }, { maxzoom: 8 }),
        ],
    };
}
