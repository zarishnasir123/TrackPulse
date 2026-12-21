import { Keyboard, LoaderCircle, LocateFixed, type LucideIcon, MapPin } from "lucide-react";
import { lazy, Suspense, useRef, useState } from "react";

import { Notice } from "@/components/shared/notice";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Skeleton } from "@/components/ui/skeleton";
import type { LngLat } from "@/features/map/geometry";
import type { DevicePosition } from "@/features/map/my-location";
import { canSearchPlaces } from "@/features/places/api";
import { readDevicePosition } from "@/features/places/device-position";
import { PlaceInput } from "@/features/places/place-input";
import { isInServiceArea } from "@/features/places/service-area";
import { cn } from "@/lib/utils";
import type { VehicleType } from "@/types/api";
import { formatDistance } from "@/utils/format";

const VehiclePlaceMap = lazy(() => import("./vehicle-place-map"));

type Method = "device" | "map" | "address";

/** An address is only useful with a search that turns it into coordinates. */
const METHODS = ([
    { method: "device", icon: LocateFixed, label: "Use my current location" },
    { method: "map", icon: MapPin, label: "Select on the map" },
    { method: "address", icon: Keyboard, label: "Enter the address" },
] satisfies { method: Method; icon: LucideIcon; label: string }[]).filter(({ method }) => method !== "address" || canSearchPlaces);

/** From here on the vehicle may stand in another street. */
const POOR_ACCURACY_M = 100;

function Picker({ start, vehicle, confirmLabel, onConfirm, onCancel }: {
    start: LngLat | null;
    vehicle?: VehicleType;
    confirmLabel: string;
    onConfirm: (point: LngLat) => void;
    onCancel: () => void;
}) {
    const [method, setMethod] = useState<Method | null>(null);
    const [point, setPoint] = useState<LngLat | null>(start);
    const [device, setDevice] = useState<DevicePosition | null>(null);
    const [locating, setLocating] = useState(false);
    const [problem, setProblem] = useState<string | null>(null);
    const [text, setText] = useState("");
    const [flights, setFlights] = useState(0);
    /** A newer choice makes the answer of an older one useless. */
    const question = useRef(0);
    const accuracy = device && point && device.lng === point.lng && device.lat === point.lat ? device.accuracy : null;

    const goTo = (next: LngLat) => {
        setPoint({ lng: next.lng, lat: next.lat });
        setFlights((count) => count + 1);
    };
    const pick = (next: LngLat) => {
        question.current += 1;
        setMethod("map");
        setProblem(null);
        setPoint(next);
    };
    const choose = async (next: Method) => {
        const asked = (question.current += 1);
        setMethod(next);
        setProblem(null);
        if (next !== "device") {
            return;
        }
        setLocating(true);
        try {
            // Read once, because the rider asked. The simulator then moves on its own.
            const position = await readDevicePosition();
            if (asked === question.current) {
                setDevice(position);
                goTo(position);
            }
        } catch (error) {
            if (asked === question.current) {
                setProblem(`${error instanceof Error ? error.message : "Your location can't be read."} Choose the place on the map or enter the address instead.`);
            }
        } finally {
            setLocating(false);
        }
    };

    return (
        <>
            <div className="grid grid-cols-3 gap-2" role="group" aria-label="How do you want to choose the place?">
                {METHODS.map(({ method: each, icon: Icon, label }) => (
                    <button
                        key={each} type="button" aria-pressed={method === each} onClick={() => void choose(each)}
                        className={cn(
                            "flex min-h-16 flex-col items-center justify-center gap-1.5 rounded-md border bg-card px-1.5 py-2 text-center text-xs leading-tight font-medium transition-colors hover:border-primary/50 hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none",
                            method === each && "border-primary bg-accent text-accent-foreground",
                        )}
                    >
                        {locating && each === "device"
                            ? <LoaderCircle className="size-4.5 animate-spin" aria-hidden="true" /> : <Icon className="size-4.5 text-primary" aria-hidden="true" />}
                        {label}
                    </button>
                ))}
            </div>
            {method === "address" ? (
                <PlaceInput
                    aria-label="Address" value={text} autoFocus placeholder="Search for a street, a shop or a district"
                    onText={setText} onPlace={(place) => {
                        setText(place.address);
                        goTo(place);
                    }}
                />
            ) : null}
            {locating ? <p role="status" className="text-xs text-muted-foreground">Finding your location. Your browser may ask for your permission.</p> : null}
            {problem ? <Notice tone="warning">{problem}</Notice> : null}
            {method === "map" ? <p role="status" className="text-xs text-muted-foreground">Click on the map or drag the vehicle.</p> : null}
            <div className="h-64 overflow-hidden rounded-md border sm:h-80">
                <Suspense fallback={<Skeleton className="size-full rounded-none" />}>
                    <VehiclePlaceMap
                        point={point} device={device} vehicle={vehicle} flights={flights} onPick={pick}
                        onRecenter={() => setFlights((count) => count + 1)}
                    />
                </Suspense>
            </div>
            {point ? (
                <div className="space-y-2">
                    <p className="text-xs text-muted-foreground tabular-nums">
                        {point.lat.toFixed(5)}, {point.lng.toFixed(5)}
                        {accuracy !== null && accuracy <= POOR_ACCURACY_M ? ` · accurate to about ${Math.round(accuracy)} m` : null}
                    </p>
                    {accuracy !== null && accuracy > POOR_ACCURACY_M ? (
                        <Notice tone="warning" title="Your location is only roughly known">
                            It can be {formatDistance(accuracy / 1000)} away from here. Drag the vehicle to the exact place.
                        </Notice>
                    ) : null}
                    {isInServiceArea(point) ? null : (
                        <Notice tone="warning">This place is outside the service area, so no order reaches the vehicle there.</Notice>
                    )}
                </div>
            ) : <p className="text-xs text-muted-foreground">Choose a place first.</p>}
            <DialogFooter>
                <Button variant="outline" onClick={onCancel}>Cancel</Button>
                <Button disabled={!point || locating} onClick={() => point && onConfirm(point)}>
                    <MapPin /> {confirmLabel}
                </Button>
            </DialogFooter>
        </>
    );
}

/**
 * Where the simulated vehicle of the demo mode stands. The same three ways as for the places of an
 * order. Real riders never get this: they always report the GPS of their phone.
 */
export function VehiclePlaceDialog({ open, onOpenChange, start, vehicle, confirmLabel, onConfirm }: {
    open: boolean;
    onOpenChange: (open: boolean) => void;
    /** Where the vehicle is now or was last, if that is known. */
    start: LngLat | null;
    vehicle?: VehicleType;
    confirmLabel: string;
    onConfirm: (point: LngLat) => void;
}) {
    return (
        <Dialog open={open} onOpenChange={onOpenChange}>
            <DialogContent className="max-h-[calc(100dvh-2rem)] gap-3 overflow-y-auto sm:max-w-2xl">
                <DialogHeader>
                    <DialogTitle>Where does the simulated vehicle stand?</DialogTitle>
                    <DialogDescription>
                        Only for demos. Dispatchers and customers see this place like a real position. A real rider always reports the GPS of the phone.
                    </DialogDescription>
                </DialogHeader>
                <Picker start={start} vehicle={vehicle} confirmLabel={confirmLabel} onConfirm={onConfirm} onCancel={() => onOpenChange(false)} />
            </DialogContent>
        </Dialog>
    );
}
