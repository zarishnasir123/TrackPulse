import type { StyleSpecification } from "maplibre-gl";

import type { MapStyle } from "../map-styles";

/** What can be seen until streets or pictures arrive. */
export const GROUND: Record<MapStyle, string> = { standard: "#f2efe8", satellite: "#2b2a25", dark: "#101d35" };

/** As free as the streets from the same place, and with all letters of Urdu. */
export const GLYPHS = "https://tiles.openfreemap.org/fonts/{fontstack}/{range}.pbf";

function ownFont(name: string) {
    return /bold|black/i.test(name) ? "Noto Sans Bold" : /italic/i.test(name) ? "Noto Sans Italic" : "Noto Sans Regular";
}

/** "Open Sans Bold" is a name. The words of an expression, such as "literal", never contain a space. */
const isFontList = (value: unknown[]): value is string[] =>
    value.length > 0 && value.every((part) => typeof part === "string" && part.includes(" "));

function replaceFonts(value: unknown): unknown {
    if (!Array.isArray(value)) {
        return value;
    }
    return isFontList(value) ? [ownFont(value[0]!)] : value.map(replaceFonts);
}

/**
 * Give a style the same fonts as all others.
 *
 * The names of our riders then appear with every provider. And when the user changes the style, the
 * map never asks for the fonts of the old style at the address of the new one.
 */
export function withOwnFonts(style: StyleSpecification): StyleSpecification {
    return {
        ...style,
        glyphs: GLYPHS,
        layers: style.layers.map((layer) => (layer.type === "symbol" && layer.layout?.["text-field"]
            ? { ...layer, layout: { ...layer.layout, "text-font": replaceFonts(layer.layout["text-font"] ?? ["Noto Sans Regular"]) as string[] } }
            : layer)),
    };
}
