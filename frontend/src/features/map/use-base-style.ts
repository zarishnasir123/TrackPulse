import type { Map as MapLibreMap, MapSourceDataEvent, StyleSpecification, TransformStyleFunction } from "maplibre-gl";
import { useCallback, useEffect, useRef, useState } from "react";

import { loadMapStyle, type MapStyle, markBroken, styleInUse, useMapStyle } from "./map-styles";

/** When so many tiles fail without a single good one in between, the rest won't come either. */
const FAILED_IN_A_ROW = 4;

/**
 * Take the routes, riders and other things of the app along to the next style.
 *
 * Without this MapLibre would remove them together with the old streets, and they would be gone for
 * some frames until React adds them again.
 */
export const keepOwnLayers = (baseSources: string[]): TransformStyleFunction => (previous, next) => {
    if (!previous) {
        return next;
    }
    const own = Object.fromEntries(Object.entries(previous.sources).filter(([id]) => !baseSources.includes(id)));
    return {
        ...next,
        sources: { ...next.sources, ...own },
        layers: [...next.layers, ...previous.layers.filter((layer) => "source" in layer && String(layer.source) in own)],
    };
};

/** The sources without which a style is useless: the pictures of a satellite map, the streets of the others. */
function mainSources(name: MapStyle, style: StyleSpecification) {
    const type = name === "satellite" ? "raster" : "vector";
    return new Map(Object.entries(style.sources).filter(([, source]) => source.type === type).map(([id, source]) => [id, JSON.stringify(source)]));
}

/** Puts the chosen style under everything else on a map, and notices when it does not work. */
export function useBaseStyle(map: MapLibreMap | null) {
    const wanted = useMapStyle(styleInUse);
    const [shown, setShown] = useState<{ name: MapStyle; style: StyleSpecification } | null>(null);
    const [streetsMissing, setStreetsMissing] = useState(false);
    const [attempt, setAttempt] = useState(0);
    const baseSources = useRef<string[]>([]);
    const startOver = useRef(false);
    const failedInARow = useRef(0);
    /** Sources that have delivered something on this map, by their definition. Two styles can share one. */
    const working = useRef(new Set<string>());

    const fail = useCallback((name: MapStyle) => {
        // Without a network the standard map would not work either, so the choice stays as it is.
        if (name === "standard" || !navigator.onLine) {
            setStreetsMissing(true);
        } else {
            markBroken(name);
        }
    }, []);

    useEffect(() => {
        if (!map) {
            return;
        }
        let isLastChoice = true;
        loadMapStyle(wanted).then((style) => {
            // Whoever clicks through the styles quickly gets the last one, whatever arrives first.
            if (!isLastChoice) {
                return;
            }
            if (startOver.current) {
                working.current.clear();
            }
            // MapLibre checks a style at once, and keeps the old one if the new one has mistakes.
            let refused = false;
            const onError = () => {
                refused = true;
            };
            map.on("error", onError);
            // Usually only the differences are exchanged. After a failure all tiles have to be asked for again.
            map.setStyle(style, { diff: !startOver.current, transformStyle: keepOwnLayers(baseSources.current) });
            map.off("error", onError);
            if (refused) {
                fail(wanted);
                return;
            }
            startOver.current = false;
            failedInARow.current = 0;
            baseSources.current = Object.keys(style.sources);
            setStreetsMissing(false);
            setShown({ name: wanted, style });
        }, () => {
            if (isLastChoice) {
                fail(wanted);
            }
        });
        return () => {
            isLastChoice = false;
        };
    }, [map, wanted, attempt, fail]);

    useEffect(() => {
        if (!map || !shown) {
            return;
        }
        const sources = mainSources(shown.name, shown.style);
        const check = (id: string) => {
            // A small map needs only one or two tiles. If none of them came, a higher number never follows.
            const nothingCame = !working.current.has(sources.get(id)!) && map.isSourceLoaded(id);
            if (nothingCame || failedInARow.current >= FAILED_IN_A_ROW) {
                // The night map uses the same streets as the standard map, so that would not help.
                fail(shown.name === "satellite" ? "satellite" : "standard");
            }
        };
        const onError = (event: object) => {
            const { sourceId = "" } = event as { sourceId?: string };
            if (sources.has(sourceId)) {
                failedInARow.current += 1;
                check(sourceId);
            }
        };
        const onData = ({ sourceId, tile }: MapSourceDataEvent) => {
            if (!tile || !sources.has(sourceId)) {
                return;
            }
            if (tile.state === "errored") {
                // There is no such tile (404). That is normal at the highest zoom levels, where MapLibre takes a coarser one.
                check(sourceId);
                return;
            }
            working.current.add(sources.get(sourceId)!);
            failedInARow.current = 0;
            setStreetsMissing(false);
        };
        map.on("error", onError);
        map.on("sourcedata", onData);
        return () => {
            map.off("error", onError);
            map.off("sourcedata", onData);
        };
    }, [map, shown, fail]);

    const retry = useCallback(() => {
        startOver.current = streetsMissing || failedInARow.current > 0;
        useMapStyle.setState({ broken: {} });
        setAttempt((count) => count + 1);
    }, [streetsMissing]);

    useEffect(() => {
        const fillGaps = () => {
            if (streetsMissing || failedInARow.current > 0) {
                retry();
            }
        };
        window.addEventListener("online", fillGaps);
        return () => window.removeEventListener("online", fillGaps);
    }, [streetsMissing, retry]);

    return { shown: shown?.name ?? null, wanted, streetsMissing, retry };
}
