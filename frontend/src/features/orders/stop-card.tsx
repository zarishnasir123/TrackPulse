import { Check, Keyboard, LoaderCircle, LocateFixed, type LucideIcon, MapPin, Pencil } from "lucide-react";
import { useEffect, useId, useRef } from "react";

import { Notice } from "@/components/shared/notice";
import { ToneBadge } from "@/components/shared/status-badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import type { LngLat } from "@/features/map/geometry";
import { StopIcon } from "@/features/map/stop-icon";
import { type StopKind, STOPS } from "@/features/map/stops";
import { canSearchPlaces } from "@/features/places/api";
import { PlaceInput } from "@/features/places/place-input";
import { cn } from "@/lib/utils";
import { config } from "@/services/env";
import { formatDistance } from "@/utils/format";

import type { Method, Stops } from "./use-stops";

const METHODS: { method: Method; icon: LucideIcon; label: string }[] = [
    { method: "device", icon: LocateFixed, label: "Use my current location" },
    { method: "map", icon: MapPin, label: "Select on the map" },
    { method: "address", icon: Keyboard, label: "Enter the address" },
];

/** From here on the pin may stand in front of the wrong house. */
const POOR_ACCURACY_M = 100;

function isInServiceArea({ lng, lat }: LngLat) {
    const [west, south, east, north] = config.serviceArea;
    return lng >= west && lng <= east && lat >= south && lat <= north;
}

function Coordinates({ point, accuracy }: { point: LngLat; accuracy: number | null }) {
    return (
        <p className="text-xs text-muted-foreground tabular-nums">
            {point.lat.toFixed(5)}, {point.lng.toFixed(5)}
            {accuracy !== null && accuracy <= POOR_ACCURACY_M ? ` · accurate to about ${Math.round(accuracy)} m` : null}
        </p>
    );
}

/** Everything about one stop: how to choose it, what was found, and the confirmation. */
export function StopCard({ kind, stops, error }: { kind: StopKind; stops: Stops; error?: string }) {
    const { address, point, accuracy, confirmed } = stops.stops[kind];
    const { method, busy, note } = stops.status[kind];
    const isActive = stops.active === kind;
    const { label } = STOPS[kind];
    const name = label.toLowerCase();
    const id = useId();
    const field = {
        id: `${id}-address`, value: address, maxLength: 255, "aria-invalid": Boolean(error), "aria-describedby": note ? `${id}-note` : undefined,
        placeholder: busy === "address" ? "Looking up the address" : method === "address" && canSearchPlaces ? "Search for a street, a shop or a district" : "Street, building, shop",
    };
    const card = useRef<HTMLElement>(null);
    const wasActive = useRef(isActive);

    useEffect(() => {
        // The button that was pressed is gone now. The keyboard continues where the next step is.
        if (isActive && !wasActive.current) {
            card.current?.focus({ preventScroll: false });
        }
        wasActive.current = isActive;
    }, [isActive]);

    return (
        <section
            ref={card} tabIndex={-1} aria-labelledby={`${id}-title`}
            className={cn("rounded-lg border p-3 outline-none transition-colors", isActive && !confirmed && "border-primary/60 bg-accent/30")}
        >
            <div className="flex items-center gap-2.5">
                <StopIcon kind={kind} />
                <h2 id={`${id}-title`} className="flex-1 text-sm font-semibold">{label}</h2>
                {confirmed ? (
                    <>
                        <ToneBadge tone="success" icon={Check}>Confirmed</ToneBadge>
                        <Button type="button" variant="ghost" size="xs" aria-label={`Change the ${name}`} onClick={() => stops.change(kind)}><Pencil /> Change</Button>
                    </>
                ) : isActive ? null : (
                    <Button type="button" variant="outline" size="xs" aria-label={`Choose the ${name}`} onClick={() => stops.activate(kind)}>{point ? "Check" : "Choose"}</Button>
                )}
            </div>

            {confirmed && point ? (
                <div className="mt-2 pl-8.5">
                    <p className="font-medium break-words">{address}</p>
                    <Coordinates point={point} accuracy={accuracy} />
                </div>
            ) : null}

            {!confirmed && isActive ? (
                <div className="mt-3 space-y-3">
                    <div className="grid grid-cols-3 gap-2" role="group" aria-label={`How do you want to choose the ${name}?`}>
                        {METHODS.map(({ method: each, icon: Icon, label: text }) => (
                            <button
                                key={each} type="button" aria-pressed={method === each} onClick={() => stops.choose(kind, each)}
                                className={cn(
                                    "flex min-h-18 flex-col items-center justify-center gap-1.5 rounded-md border bg-card px-1.5 py-2 text-center text-xs leading-tight font-medium transition-colors hover:border-primary/50 hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none",
                                    method === each && "border-primary bg-accent text-accent-foreground",
                                )}
                            >
                                {busy === "position" && each === "device"
                                    ? <LoaderCircle className="size-4.5 animate-spin" aria-hidden="true" /> : <Icon className="size-4.5 text-primary" aria-hidden="true" />}
                                {text}
                            </button>
                        ))}
                    </div>

                    {busy === "position" ? (
                        <p role="status" className="text-xs text-muted-foreground">Finding your location. Your browser may ask for your permission.</p>
                    ) : method === null && !point ? (
                        <p className="text-xs text-muted-foreground">
                            Your location is read once, only when you press the button, and used only for this order.
                            {canSearchPlaces ? " The address service Photon looks up its name." : null}
                        </p>
                    ) : method === "map" && !point ? (
                        <p role="status" className="font-medium">Click on the map to set the {name}.</p>
                    ) : null}

                    {method === "address" || point ? (
                        <div className="space-y-1.5">
                            <label htmlFor={field.id} className="text-xs font-medium">Address</label>
                            {method === "address" ? (
                                <PlaceInput
                                    {...field} autoFocus={!point} hasPlace={point !== null}
                                    onText={(text) => stops.type(kind, text)} onPlace={(place) => stops.choosePlace(kind, place)}
                                />
                            ) : <Input {...field} autoComplete="off" onChange={(event) => stops.type(kind, event.target.value)} />}
                            {address && !point ? (
                                <p className="text-xs text-muted-foreground">Choose a suggestion, or click on the map where it is.</p>
                            ) : null}
                        </div>
                    ) : null}

                    {note ? (
                        <div id={`${id}-note`}>
                            {note.tone === "warning" ? <Notice tone="warning">{note.text}</Notice>
                                : <p role="status" className="text-xs text-muted-foreground">{note.text}</p>}
                        </div>
                    ) : null}

                    {point ? (
                        <>
                            {accuracy !== null && accuracy > POOR_ACCURACY_M ? (
                                <Notice tone="warning" title="Your location is only roughly known">
                                    It can be {formatDistance(accuracy / 1000)} away from here. Drag the pin to the exact place.
                                </Notice>
                            ) : null}
                            {isInServiceArea(point) ? null : (
                                <Notice tone="warning">This place seems to be outside of the area where our riders drive.</Notice>
                            )}
                            <div className="flex flex-wrap items-center justify-between gap-3">
                                <Coordinates point={point} accuracy={accuracy} />
                                <Button type="button" size="sm" disabled={busy !== null || !address.trim()} onClick={() => stops.confirm(kind)}>
                                    <Check /> Confirm the {name}
                                </Button>
                            </div>
                        </>
                    ) : null}
                </div>
            ) : null}
            {error ? <p role="alert" className="mt-2 text-xs text-danger">{error}</p> : null}
        </section>
    );
}
