import { zodResolver } from "@hookform/resolvers/zod";
import { Clock3, Crosshair, LoaderCircle, Route as RouteIcon } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Controller, useForm, useWatch } from "react-hook-form";
import { useNavigate } from "react-router";
import { toast } from "sonner";
import { z } from "zod";

import { Field } from "@/components/shared/field";
import { Notice } from "@/components/shared/notice";
import { SubmitButton } from "@/components/shared/submit-button";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { BaseMap } from "@/features/map/base-map";
import { FitTo } from "@/features/map/fit";
import { kilometresBetween, type LngLat } from "@/features/map/geometry";
import { MapControls } from "@/features/map/map-controls";
import { RouteLine } from "@/features/map/route-line";
import { StopIcon } from "@/features/map/stop-icon";
import { StopMarker } from "@/features/map/stop-marker";
import { type StopKind, STOPS } from "@/features/map/stops";
import { canSearchPlaces, placeAt } from "@/features/places/api";
import { PlaceInput } from "@/features/places/place-input";
import { useRoute } from "@/features/routing/api";
import { cn } from "@/lib/utils";
import { toApiError } from "@/services/api-client";
import type { NewOrder } from "@/types/api";
import { formatDistance, formatDuration } from "@/utils/format";

import { usePlaceOrder } from "./api";

const SHORTEST_WAY_KM = 0.02;

const stop = (name: string) => z.object({
    address: z.string().trim().min(1, `Enter the ${name} address.`).max(255, "Use at most 255 characters."),
    point: z.object({ lng: z.number(), lat: z.number() }).nullable(),
}).refine(({ point }) => point !== null, {
    path: ["address"], message: "Choose a suggestion or click on the map, so that the rider finds the place.",
});

const schema = z.object({
    pickup: stop("pickup"),
    dropoff: stop("drop-off"),
    description: z.string().trim().max(2000),
    delivery_instructions: z.string().trim().max(2000),
}).refine(({ pickup, dropoff }) => !pickup.point || !dropoff.point || kilometresBetween(pickup.point, dropoff.point) > SHORTEST_WAY_KM, {
    path: ["dropoff", "address"], message: "Pickup and drop-off are the same place.",
});

type OrderFields = z.infer<typeof schema>;

const OTHER: Record<StopKind, StopKind> = { pickup: "dropoff", dropoff: "pickup" };

/** Where the server's answer belongs in this form. */
const FIELD_OF: Record<string, "pickup.address" | "dropoff.address" | "description" | "delivery_instructions"> = {
    pickup_address: "pickup.address", pickup_latitude: "pickup.address", pickup_longitude: "pickup.address",
    dropoff_address: "dropoff.address", dropoff_latitude: "dropoff.address", dropoff_longitude: "dropoff.address",
    description: "description", delivery_instructions: "delivery_instructions",
};

/** These two mean that no rider could ever drive this way, so the order would be stuck. */
const IMPOSSIBLE: Record<string, string> = {
    outside_service_area: "One of the places is outside the area where TrackPulse riders drive.",
    route_not_found: "There is no road between these two places.",
};

function payload({ pickup, dropoff, description, delivery_instructions }: OrderFields): NewOrder {
    return {
        pickup_address: pickup.address,
        pickup_latitude: pickup.point!.lat.toFixed(6),
        pickup_longitude: pickup.point!.lng.toFixed(6),
        dropoff_address: dropoff.address,
        dropoff_latitude: dropoff.point!.lat.toFixed(6),
        dropoff_longitude: dropoff.point!.lng.toFixed(6),
        description,
        delivery_instructions,
    };
}

export function Component() {
    const navigate = useNavigate();
    const placeOrder = usePlaceOrder();
    const [chosen, setChosen] = useState<StopKind>("pickup");
    const [looking, setLooking] = useState<StopKind | null>(null);
    const [problem, setProblem] = useState<string | null>(null);
    const lookup = useRef<AbortController | null>(null);
    const form = useForm<OrderFields>({
        resolver: zodResolver(schema),
        defaultValues: {
            pickup: { address: "", point: null }, dropoff: { address: "", point: null }, description: "", delivery_instructions: "",
        },
    });
    const { errors } = form.formState;
    const [pickup, dropoff] = useWatch({ control: form.control, name: ["pickup", "dropoff"] });
    const route = useRoute(pickup.point, dropoff.point, { keepPrevious: true });
    const complete = Boolean(pickup.point && dropoff.point);
    const impossible = complete && route.error ? IMPOSSIBLE[toApiError(route.error).code] : undefined;

    useEffect(() => () => lookup.current?.abort(), []);

    const setStop = (kind: StopKind, point: LngLat, address: string) => {
        form.setValue(kind, { address, point }, { shouldDirty: true });
        form.clearErrors(`${kind}.address`);
        if (!form.getValues(OTHER[kind]).point) {
            setChosen(OTHER[kind]);
        }
    };

    /** Put a marker on the map and look up what is there. Without an answer the customer names the place. */
    const pick = async (kind: StopKind, point: LngLat) => {
        lookup.current?.abort();
        const controller = new AbortController();
        lookup.current = controller;
        const coordinates = `${point.lat.toFixed(5)}, ${point.lng.toFixed(5)}`;
        setStop(kind, point, canSearchPlaces ? "" : `Place at ${coordinates}`);
        if (!canSearchPlaces) {
            return;
        }
        setLooking(kind);
        const found = await placeAt(point, controller.signal).catch(() => null);
        if (!controller.signal.aborted) {
            setStop(kind, point, found?.address ?? `Place at ${coordinates}`);
            setLooking(null);
        }
    };

    const useMyLocation = () => {
        if (!("geolocation" in navigator)) {
            toast.error("This browser can't find your location");
            return;
        }
        navigator.geolocation.getCurrentPosition(
            ({ coords }) => void pick("pickup", { lng: coords.longitude, lat: coords.latitude }),
            (error) => toast.error("Your location is not available", {
                description: error.code === error.PERMISSION_DENIED
                    ? "Allow it in the browser's settings for this page, or click on the map."
                    : "Click on the map instead.",
            }),
            { enableHighAccuracy: true, timeout: 10_000 },
        );
    };

    const submit = form.handleSubmit(async (fields) => {
        setProblem(null);
        try {
            const order = await placeOrder.mutateAsync(payload(fields));
            toast.success(`Order #${order.id} is placed`, { description: "We are looking for the nearest rider." });
            void navigate(`/customer/orders/${order.id}/track`, { replace: true });
        } catch (error) {
            const { status, fields: refused, message } = toApiError(error);
            if (status === 0) {
                setProblem("TrackPulse did not answer. Look into My orders before you try again, so that nothing is ordered twice.");
                return;
            }
            const known = Object.entries(refused).filter(([name]) => name in FIELD_OF);
            known.forEach(([name, messages]) => form.setError(FIELD_OF[name]!, { type: "server", message: messages[0] }));
            setProblem(known.length > 0 ? null : message);
        }
    });

    return (
        <div className="flex flex-col lg:h-full lg:flex-row">
            <form onSubmit={submit} noValidate className="order-2 flex flex-col border-t bg-card lg:order-1 lg:min-h-0 lg:max-w-md lg:basis-md lg:border-t-0 lg:border-r">
                <div className="flex-1 space-y-5 p-4 sm:p-6 lg:overflow-y-auto">
                    <div>
                        <h1 className="text-xl font-semibold">New order</h1>
                        <p className="mt-0.5 text-muted-foreground">Where should a rider pick up the parcel, and where does it go?</p>
                    </div>
                    {problem ? <Notice tone="danger">{problem}</Notice> : null}

                    {(["pickup", "dropoff"] as const).map((kind) => (
                        <div key={kind} className="flex gap-3">
                            <StopIcon kind={kind} className="mt-6.5" />
                            <Field
                                label={STOPS[kind].label} className="min-w-0 flex-1" error={errors[kind]?.address?.message}
                                hint={looking === kind ? (
                                    <span className="inline-flex items-center gap-1.5"><LoaderCircle className="size-3 animate-spin" /> Looking up the address</span>
                                ) : form.getValues(kind).point ? "Add a floor, a shop or a name if it helps. The marker can be dragged." : undefined}
                            >
                                {(control) => (
                                    <Controller
                                        control={form.control}
                                        name={kind}
                                        render={({ field }) => (
                                            <PlaceInput
                                                {...control}
                                                ref={field.ref}
                                                value={field.value.address}
                                                placeholder={canSearchPlaces ? "Search, or click on the map" : "Click on the map, then name the place"}
                                                maxLength={255}
                                                onFocus={() => setChosen(kind)}
                                                // An empty field is a new start. Otherwise an old marker could stay unnoticed.
                                                onText={(address) => field.onChange({ address, point: address.trim() ? field.value.point : null })}
                                                onPlace={({ address, lng, lat }) => setStop(kind, { lng, lat }, address)}
                                            />
                                        )}
                                    />
                                )}
                            </Field>
                        </div>
                    ))}
                    <Button type="button" variant="outline" size="sm" className="ml-9" onClick={useMyLocation}>
                        <Crosshair /> Pick up at my location
                    </Button>

                    <div className="space-y-4 border-t pt-5">
                        <Field label="What are you sending?" optional error={errors.description?.message}>
                            {(control) => <Textarea {...control} {...form.register("description")} rows={2} maxLength={2000} placeholder="Documents, a small box …" />}
                        </Field>
                        <Field label="Instructions for the rider" optional error={errors.delivery_instructions?.message}>
                            {(control) => <Textarea {...control} {...form.register("delivery_instructions")} rows={2} maxLength={2000} placeholder="Ring twice, use the side entrance …" />}
                        </Field>
                    </div>
                </div>

                <div className="space-y-3 border-t p-4 sm:px-6">
                    {impossible ? <Notice tone="danger">{impossible}</Notice> : complete && route.isError ? (
                        <Notice tone="warning">The distance can't be calculated right now. You can still place the order.</Notice>
                    ) : (
                        <dl className="grid grid-cols-2 gap-3" aria-live="polite">
                            {([
                                [RouteIcon, "Distance by road", route.data && complete ? formatDistance(route.data.distanceKm) : null],
                                [Clock3, "Usual drive", route.data && complete ? `about ${formatDuration(route.data.durationSeconds)}` : null],
                            ] as const).map(([Icon, label, value]) => (
                                <div key={label} className="rounded-md bg-muted/70 px-3 py-2">
                                    <dt className="flex items-center gap-1.5 text-xs text-muted-foreground"><Icon className="size-3.5" aria-hidden="true" /> {label}</dt>
                                    <dd className={cn("mt-0.5 font-semibold tabular-nums", route.isFetching && "animate-pulse")}>{value ?? (complete ? "Calculating" : "–")}</dd>
                                </div>
                            ))}
                        </dl>
                    )}
                    <SubmitButton busy={placeOrder.isPending} disabled={Boolean(impossible) || looking !== null} size="lg" className="w-full">Place order</SubmitButton>
                    <p className="text-center text-xs text-muted-foreground">The drive is an estimate. It starts once a rider has the parcel.</p>
                </div>
            </form>

            <div className="relative order-1 h-[38dvh] shrink-0 lg:order-2 lg:h-auto lg:flex-1">
                <BaseMap
                    label="Choose the places on the map" cursor="crosshair"
                    onClick={({ lngLat }) => void pick(chosen, { lng: lngLat.lng, lat: lngLat.lat })}
                >
                    {route.data && complete && !impossible ? <RouteLine points={route.data.points} /> : null}
                    {(["pickup", "dropoff"] as const).map((kind) => {
                        const { point } = kind === "pickup" ? pickup : dropoff;
                        return point ? <StopMarker key={kind} kind={kind} point={point} onMove={(moved) => void pick(kind, moved)} /> : null;
                    })}
                    {pickup.point && dropoff.point ? (
                        <FitTo points={[pickup.point, dropoff.point]} when={`${pickup.point.lng},${pickup.point.lat},${dropoff.point.lng},${dropoff.point.lat}`} padding={{ top: 110, right: 70, bottom: 60, left: 60 }} />
                    ) : null}
                    <MapControls />
                </BaseMap>
                <div className="absolute top-3 left-3 flex overflow-hidden rounded-md border bg-card shadow-sm" role="group" aria-label="A click on the map sets">
                    {(["pickup", "dropoff"] as const).map((kind) => (
                        <button
                            key={kind} type="button" aria-pressed={chosen === kind} onClick={() => setChosen(kind)}
                            className={cn(
                                "flex h-9 items-center gap-2 px-3 text-xs font-medium transition-colors hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none focus-visible:ring-inset pointer-coarse:h-11",
                                chosen === kind ? "bg-accent text-accent-foreground" : "text-muted-foreground",
                            )}
                        >
                            <StopIcon kind={kind} className="size-5" /> Set {STOPS[kind].label.toLowerCase()}
                        </button>
                    ))}
                </div>
            </div>
        </div>
    );
}
