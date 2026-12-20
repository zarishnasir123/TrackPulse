import type { GeoJSONSource } from "maplibre-gl";
import { type ReactNode, useEffect, useState } from "react";
import { Layer, type MapMouseEvent, Source, useMap } from "react-map-gl/maplibre";

import { BaseMap } from "@/features/map/base-map";
import { boundsOf } from "@/features/map/geometry";
import { MapControls } from "@/features/map/map-controls";
import { useUi } from "@/stores/ui-store";

import type { Fleet } from "./fleet";
import { FLEET_IMAGES } from "./marker-images";
import { describeRider, type ShownRider } from "./use-fleet";

const SOURCE = "fleet";
const REDRAW_MS = 90;
const NOBODY = { type: "FeatureCollection" as const, features: [] };

/**
 * Writes the moving riders into the map's own data. One source holds all of them, and the map draws
 * and groups them on the GPU, so hundreds of riders need no more elements on the page than one.
 */
function FleetSource({ fleet, shownIds, selectedId }: { fleet: Fleet; shownIds: ReadonlySet<number>; selectedId: number | null }) {
    const { current: map } = useMap();
    const dark = useUi((state) => state.dark);

    useEffect(() => {
        if (!map) {
            return;
        }
        let drawnAt = 0;
        let timer: ReturnType<typeof setTimeout> | undefined;
        const draw = () => {
            timer = undefined;
            drawnAt = performance.now();
            const source = map.getSource(SOURCE) as GeoJSONSource | undefined;
            source?.setData({
                type: "FeatureCollection",
                features: fleet.frames().filter(({ rider }) => shownIds.has(rider.rider_id)).map(({ rider, frame }) => {
                    const { marker, username } = describeRider(rider);
                    return {
                        type: "Feature" as const,
                        geometry: { type: "Point" as const, coordinates: [frame.lng, frame.lat] },
                        properties: {
                            id: rider.rider_id, name: username, image: `rider-${marker}`, selected: rider.rider_id === selectedId,
                            heading: frame.heading ?? 0, moving: frame.heading !== null && marker !== "STALE",
                        },
                    };
                }),
            });
        };
        const schedule = () => {
            timer ??= setTimeout(draw, Math.max(0, REDRAW_MS - (performance.now() - drawnAt)));
        };
        schedule();
        // Another theme is another style, and a new style starts with an empty source.
        map.on("styledata", schedule);
        const leave = fleet.subscribeFrames(schedule);
        return () => {
            clearTimeout(timer);
            map.off("styledata", schedule);
            leave();
        };
    }, [map, fleet, shownIds, selectedId]);

    const ink = dark ? "#e6ebf3" : "#14213a";
    const paper = dark ? "#0b1322" : "#ffffff";
    return (
        <Source id={SOURCE} type="geojson" data={NOBODY} cluster clusterMaxZoom={13} clusterRadius={40}>
            <Layer
                id="fleet-clusters" type="circle" filter={["has", "point_count"]}
                paint={{
                    "circle-color": "#1f3357", "circle-stroke-color": "#ffffff", "circle-stroke-width": 2,
                    "circle-radius": ["step", ["get", "point_count"], 15, 10, 19, 50, 25],
                }}
            />
            <Layer
                id="fleet-counts" type="symbol" filter={["has", "point_count"]}
                layout={{ "text-field": ["get", "point_count_abbreviated"], "text-font": ["Noto Sans Bold"], "text-size": 12, "text-allow-overlap": true }}
                paint={{ "text-color": "#ffffff" }}
            />
            <Layer
                id="fleet-selected" type="circle" filter={["all", ["!", ["has", "point_count"]], ["get", "selected"]]}
                paint={{ "circle-radius": 21, "circle-color": "#0a7783", "circle-opacity": 0.22, "circle-stroke-color": "#0a7783", "circle-stroke-width": 1.5 }}
            />
            <Layer
                id="fleet-arrows" type="symbol" filter={["all", ["!", ["has", "point_count"]], ["get", "moving"]]}
                layout={{
                    "icon-image": "rider-arrow", "icon-rotate": ["get", "heading"], "icon-rotation-alignment": "map",
                    "icon-allow-overlap": true, "icon-ignore-placement": true,
                }}
            />
            <Layer
                id="fleet-riders" type="symbol" filter={["!", ["has", "point_count"]]}
                layout={{
                    "icon-image": ["get", "image"], "icon-allow-overlap": true, "icon-ignore-placement": true,
                    "text-field": ["step", ["zoom"], "", 12.5, ["get", "name"]], "text-font": ["Noto Sans Regular"], "text-size": 11,
                    "text-offset": [0, 1.4], "text-anchor": "top", "text-optional": true,
                }}
                paint={{ "text-color": ink, "text-halo-color": paper, "text-halo-width": 1.5 }}
            />
        </Source>
    );
}

export function FleetMap({ fleet, riders, selectedId = null, onSelect, children, fullscreen, onFullscreen, following, onFollow, onMovedByHand }: {
    fleet: Fleet;
    /** The riders that pass the filters. */
    riders: ShownRider[];
    selectedId?: number | null;
    onSelect?: (riderId: number | null) => void;
    /** More things to draw, such as the route of the selected rider. */
    children?: ReactNode;
    fullscreen?: boolean;
    onFullscreen?: () => void;
    following?: boolean;
    onFollow?: () => void;
    onMovedByHand?: () => void;
}) {
    const [shownIds, setShownIds] = useState<ReadonlySet<number>>(new Set());
    const ids = riders.map((rider) => rider.rider_id);
    if (ids.length !== shownIds.size || ids.some((id) => !shownIds.has(id))) {
        setShownIds(new Set(ids));
    }
    const [pointing, setPointing] = useState(false);

    const click = async ({ target, features }: MapMouseEvent & { features?: { layer: { id: string }; properties: Record<string, unknown>; geometry: GeoJSON.Geometry }[] }) => {
        const feature = features?.[0];
        if (!feature) {
            onSelect?.(null);
        } else if (feature.layer.id === "fleet-clusters" && feature.geometry.type === "Point") {
            const source = target.getSource(SOURCE) as GeoJSONSource;
            const zoom = await source.getClusterExpansionZoom(Number(feature.properties.cluster_id));
            target.easeTo({ center: feature.geometry.coordinates as [number, number], zoom: zoom + 0.5 });
        } else {
            onSelect?.(Number(feature.properties.id));
        }
    };

    return (
        <BaseMap
            label="Live map of all riders. The list next to it has the same information."
            images={FLEET_IMAGES}
            interactiveLayerIds={["fleet-clusters", "fleet-riders"]}
            cursor={pointing ? "pointer" : "grab"}
            onMouseEnter={() => setPointing(true)}
            onMouseLeave={() => setPointing(false)}
            onClick={(event) => void click(event)}
            onDragStart={onMovedByHand}
        >
            <FleetSource fleet={fleet} shownIds={shownIds} selectedId={selectedId} />
            {children}
            <FitRiders fleet={fleet} ready={shownIds.size > 0} />
            <FleetControls
                fleet={fleet} shownIds={shownIds} fullscreen={fullscreen} onFullscreen={onFullscreen} following={following} onFollow={onFollow}
                onFit={onMovedByHand}
            />
        </BaseMap>
    );
}

const pointsOf = (fleet: Fleet, ids?: ReadonlySet<number>) =>
    fleet.frames().filter(({ rider }) => !ids || ids.has(rider.rider_id)).map(({ frame }) => frame);

/** Once, when the first riders appear. Later the dispatcher decides what they look at. */
function FitRiders({ fleet, ready }: { fleet: Fleet; ready: boolean }) {
    const { current: map } = useMap();
    useEffect(() => {
        const points = pointsOf(fleet);
        if (map && ready && points.length > 0) {
            map.fitBounds(boundsOf(points), { padding: 70, maxZoom: 14, duration: 500 });
        }
    }, [map, fleet, ready]);
    return null;
}

function FleetControls({ fleet, shownIds, onFit, ...controls }: {
    fleet: Fleet;
    shownIds: ReadonlySet<number>;
    onFit?: () => void;
    fullscreen?: boolean;
    onFullscreen?: () => void;
    following?: boolean;
    onFollow?: () => void;
}) {
    const { current: map } = useMap();
    return (
        <MapControls
            {...controls}
            onFit={() => {
                const points = pointsOf(fleet, shownIds);
                onFit?.();
                if (map && points.length > 0) {
                    map.fitBounds(boundsOf(points), { padding: 70, maxZoom: 15, duration: 600 });
                }
            }}
        />
    );
}
