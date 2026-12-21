import { createContext, useContext } from "react";

import type { MapStyle } from "./map-styles";

interface Look {
    /** The route that is still ahead, the part behind the rider, and a way that nobody drives yet. */
    ahead: string;
    passed: string;
    planned: string;
    casing: string;
    /** Names of riders. */
    ink: string;
    paper: string;
    /** The ring around a selected rider. */
    accent: string;
}

/** What lies on a map needs other colours on white streets than on roofs or at night. */
const LOOKS: Record<MapStyle, Look> = {
    standard: {
        ahead: "#087f8c", passed: "#8996ac", planned: "#3f5270", casing: "#ffffff", ink: "#14213a", paper: "#ffffff", accent: "#087f8c",
    },
    satellite: {
        ahead: "#2fe6dc", passed: "#d3dbe8", planned: "#ffffff", casing: "#06222b", ink: "#ffffff", paper: "#0a1a24", accent: "#2fe6dc",
    },
    dark: {
        ahead: "#37ddd4", passed: "#61779f", planned: "#f0c36d", casing: "#061021", ink: "#f2f6fd", paper: "#0b1526", accent: "#37ddd4",
    },
};

export const MapLookContext = createContext<MapStyle>("standard");

/** The style that a map really shows. It changes only after the new style has arrived. */
export const useShownMapStyle = () => useContext(MapLookContext);
export const useMapLook = () => LOOKS[useShownMapStyle()];
