import { ArrowLeft, Bike, MapPinOff, Search } from "lucide-react";
import { useEffect, useState } from "react";
import { useMap } from "react-map-gl/maplibre";
import { Link, useSearchParams } from "react-router";

import { ConnectionIndicator } from "@/components/shared/connection-indicator";
import { Notice } from "@/components/shared/notice";
import { Fact } from "@/components/shared/page";
import { EmptyState, ListSkeleton } from "@/components/shared/states";
import { DeliveryBadge } from "@/components/shared/status-badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { RiderLine } from "@/features/delivery/rider-line";
import { nextStop, VEHICLE_LABELS } from "@/features/delivery/status";
import { StopsList } from "@/features/delivery/stops-list";
import { useDispatchOrder } from "@/features/dispatch/api";
import { stopsOf } from "@/features/map/geometry";
import { StopMarker } from "@/features/map/stop-marker";
import { useFullscreen } from "@/features/map/use-fullscreen";
import { ProgressLine } from "@/features/tracking/progress-line";
import { useRouteAhead } from "@/features/tracking/use-route-ahead";
import { useNow } from "@/hooks/use-now";
import { cn } from "@/lib/utils";
import { formatAgo, formatDistance, formatDuration, formatFullDate, plural } from "@/utils/format";

import type { Fleet } from "./fleet";
import { FleetMap } from "./fleet-map";
import { LookBadge, LookDot } from "./look-badge";
import { type Look, LOOKS } from "./looks";
import { type ShownRider, useFleet } from "./use-fleet";

type Filter = Look | "STALE";

const FILTERS = Object.keys(LOOKS) as Filter[];

const matches = (rider: ShownRider, filter: Filter) => (filter === "STALE" ? rider.stale : rider.look === filter);

function Signal({ rider }: { rider: ShownRider }) {
    useNow(5000);
    if (!rider.location) {
        return <span className="text-warning">no GPS yet</span>;
    }
    return <span className={rider.stale ? "text-warning" : undefined}>GPS {formatAgo(rider.location.recorded_at)}</span>;
}

/** Keeps the camera on the selected rider until somebody drags the map. */
function FollowRider({ fleet, rider, following }: { fleet: Fleet; rider: ShownRider; following: boolean }) {
    const { current: map } = useMap();
    const sequence = rider.location?.sequence;
    useEffect(() => {
        const { location } = rider;
        if (map && following && location) {
            map.easeTo({ center: [location.longitude, location.latitude], zoom: Math.max(map.getZoom(), 14.5), duration: 900 });
        }
        // Only a new position moves the camera, not every other change of the rider.
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [map, fleet, following, rider.rider_id, sequence]);
    return null;
}

/** The delivery of the selected rider on the map: both stops and the way that is left. */
function SelectedRoute({ rider, fleet, ahead, stops }: {
    rider: ShownRider;
    fleet: Fleet;
    ahead: ReturnType<typeof useRouteAhead>;
    stops: ReturnType<typeof stopsOf>;
}) {
    const glide = fleet.glideOf(rider.rider_id);
    const target = rider.delivery_status ? nextStop(rider.delivery_status) : null;
    return (
        <>
            {glide && ahead.points && ahead.measured ? <ProgressLine glide={glide} route={ahead.measured} points={ahead.points} beforeId="fleet-clusters" /> : null}
            <StopMarker kind="pickup" point={stops.pickup} faded={target === "dropoff"} />
            <StopMarker kind="dropoff" point={stops.dropoff} />
        </>
    );
}

function RiderList({ riders, total, loading, text, onText, filter, onFilter, counts, onSelect }: {
    riders: ShownRider[];
    total: number;
    loading: boolean;
    text: string;
    onText: (text: string) => void;
    filter: Filter | null;
    onFilter: (filter: Filter | null) => void;
    counts: Record<Filter, number>;
    onSelect: (riderId: number) => void;
}) {
    return (
        <>
            <div className="space-y-3 border-b p-4">
                <div className="relative">
                    <Search className="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden="true" />
                    <Input type="search" aria-label="Search riders" placeholder="Search riders" value={text} onChange={(event) => onText(event.target.value)} className="h-9 pl-8" />
                </div>
                <div className="flex flex-wrap gap-1.5" role="group" aria-label="Status">
                    {FILTERS.filter((each) => counts[each] > 0 || each === filter).map((each) => (
                        <button
                            key={each} type="button" aria-pressed={filter === each} onClick={() => onFilter(filter === each ? null : each)}
                            className={cn(
                                "inline-flex h-7 items-center gap-1.5 rounded-md border px-2 text-xs font-medium transition-colors hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none pointer-coarse:h-9",
                                filter === each && "border-primary bg-accent text-accent-foreground",
                            )}
                        >
                            <LookDot look={each} className="size-2" /> {LOOKS[each].label} <span className="text-muted-foreground tabular-nums">{counts[each]}</span>
                        </button>
                    ))}
                </div>
            </div>
            <div className="min-h-0 flex-1 overflow-y-auto">
                {loading ? <ListSkeleton rows={6} /> : riders.length === 0 ? (
                    <EmptyState icon={Bike} title={total === 0 ? "No rider is online" : "No rider matches"} className="py-10">
                        {total === 0 ? "Riders appear here as soon as they go online." : "Change the search or the status."}
                    </EmptyState>
                ) : (
                    <ul className="divide-y">
                        {riders.map((rider) => (
                            <li key={rider.rider_id}>
                                <button
                                    type="button" onClick={() => onSelect(rider.rider_id)}
                                    className="flex w-full items-center justify-between gap-3 px-4 py-2.5 text-left hover:bg-muted/60 focus-visible:bg-muted focus-visible:outline-none"
                                >
                                    <span className="min-w-0">
                                        <span className="block truncate font-medium">{rider.username}</span>
                                        <span className="block truncate text-xs text-muted-foreground">
                                            <Signal rider={rider} />{rider.order_id ? ` · order #${rider.order_id}` : null}
                                        </span>
                                    </span>
                                    <LookBadge look={rider.look} />
                                </button>
                            </li>
                        ))}
                    </ul>
                )}
            </div>
        </>
    );
}

function RiderDetails({ rider, ahead, onBack }: { rider: ShownRider; ahead: ReturnType<typeof useRouteAhead>; onBack: () => void }) {
    const order = useDispatchOrder(rider.order_id);
    const target = rider.delivery_status ? nextStop(rider.delivery_status) : null;
    return (
        <div className="min-h-0 flex-1 space-y-4 overflow-y-auto p-4">
            <Button variant="ghost" size="sm" className="-ml-2" onClick={onBack}><ArrowLeft /> All riders</Button>
            <div className="flex items-center justify-between gap-3">
                <RiderLine rider={{ name: rider.username, vehicle_type: rider.vehicle_type }} />
                <LookBadge look={rider.look} />
            </div>
            {rider.stale ? (
                <Notice tone="warning" icon={MapPinOff} title={rider.location ? "No current GPS signal" : "No position yet"}>
                    {rider.location ? `The last position is from ${formatFullDate(rider.location.recorded_at)}.` : "This rider has not reported a position."}
                </Notice>
            ) : null}
            <dl className="grid grid-cols-2 gap-4 border-t pt-4">
                <Fact label="Vehicle">{VEHICLE_LABELS[rider.vehicle_type]}</Fact>
                <Fact label="Last position"><Signal rider={rider} /></Fact>
                {rider.location ? (
                    <Fact label="Coordinates" className="col-span-2">{rider.location.latitude.toFixed(5)}, {rider.location.longitude.toFixed(5)}</Fact>
                ) : null}
            </dl>
            {rider.order_id && rider.delivery_status ? (
                <section className="space-y-4 border-t pt-4" aria-label="Current delivery">
                    <div className="flex items-center justify-between gap-3">
                        <h2 className="font-semibold">Order #{rider.order_id}</h2>
                        <DeliveryBadge status={rider.delivery_status} />
                    </div>
                    {ahead.remainingKm !== null && ahead.remainingSeconds !== null ? (
                        <p>
                            <b className="font-semibold">{formatDistance(ahead.remainingKm)}</b> to the {target === "dropoff" ? "drop-off" : "pickup"},
                            about {formatDuration(Math.max(60, ahead.remainingSeconds))} without traffic
                        </p>
                    ) : null}
                    {order.data ? <StopsList pickup={order.data.order.pickup_address} dropoff={order.data.order.dropoff_address} /> : null}
                    <Button asChild variant="outline" className="w-full"><Link to={`/dispatch/orders/${rider.order_id}`}>Open the order</Link></Button>
                </section>
            ) : <p className="border-t pt-4 text-muted-foreground">No delivery at the moment.</p>}
        </div>
    );
}

export function Component() {
    const { fleet, riders, connection } = useFleet();
    const [params, setParams] = useSearchParams();
    const [text, setText] = useState("");
    const [filter, setFilter] = useState<Filter | null>(null);
    const [following, setFollowing] = useState(true);
    const [fullscreen, toggleFullscreen] = useFullscreen();

    const selected = riders.find((rider) => rider.rider_id === Number(params.get("rider"))) ?? null;
    const select = (riderId: number | null) => {
        setFollowing(true);
        setParams(riderId === null ? {} : { rider: String(riderId) }, { replace: true });
    };
    const counts = Object.fromEntries(FILTERS.map((each) => [each, riders.filter((rider) => matches(rider, each)).length])) as Record<Filter, number>;
    const wanted = text.trim().toLowerCase();
    const shown = riders.filter((rider) => (!filter || matches(rider, filter)) && (
        !wanted || rider.username.toLowerCase().includes(wanted) || String(rider.order_id ?? "") === wanted.replace("#", "")
    ));

    const order = useDispatchOrder(selected?.order_id ?? null);
    const stops = order.data ? stopsOf(order.data.order) : null;
    const target = selected?.delivery_status ? nextStop(selected.delivery_status) : null;
    const position = selected?.location ? { lng: selected.location.longitude, lat: selected.location.latitude } : null;
    const ahead = useRouteAhead(position, stops && target && stops[target], selected && target ? `${selected.delivery_id}-${target}` : null);

    return (
        <div className={cn("flex h-full flex-col bg-background lg:flex-row", fullscreen && "fixed inset-0 z-40")}>
            <div className="relative min-h-0 flex-1">
                <FleetMap
                    fleet={fleet} riders={selected && !shown.includes(selected) ? [...shown, selected] : shown} selectedId={selected?.rider_id ?? null}
                    onSelect={select} fullscreen={fullscreen} onFullscreen={toggleFullscreen} following={following}
                    onFollow={selected ? () => setFollowing(!following) : undefined} onMovedByHand={() => setFollowing(false)}
                >
                    {selected && stops ? <SelectedRoute rider={selected} fleet={fleet} ahead={ahead} stops={stops} /> : null}
                    {selected ? <FollowRider fleet={fleet} rider={selected} following={following} /> : null}
                </FleetMap>
            </div>
            <aside aria-label="Riders" className="flex h-[46dvh] shrink-0 flex-col border-t bg-card lg:h-auto lg:w-96 lg:border-t-0 lg:border-l">
                <div className="flex items-center justify-between gap-3 border-b px-4 py-3">
                    <div>
                        <h1 className="text-base font-semibold">Live fleet</h1>
                        <p className="text-xs text-muted-foreground">{plural(riders.length, "rider")} online or on a delivery</p>
                    </div>
                    <ConnectionIndicator state={connection} title="Positions update by themselves" />
                </div>
                {connection === "reconnecting" ? (
                    <div className="px-4 pt-4"><Notice tone="warning">The connection is lost. Trying again, the map shows the last known positions.</Notice></div>
                ) : null}
                {selected ? <RiderDetails key={selected.rider_id} rider={selected} ahead={ahead} onBack={() => select(null)} /> : (
                    <RiderList
                        riders={shown} total={riders.length} loading={connection === "connecting"} text={text} onText={setText}
                        filter={filter} onFilter={setFilter} counts={counts} onSelect={select}
                    />
                )}
            </aside>
        </div>
    );
}
