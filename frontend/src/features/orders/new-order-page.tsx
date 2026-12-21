import { zodResolver } from "@hookform/resolvers/zod";
import { Clock3, Route as RouteIcon } from "lucide-react";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { useNavigate } from "react-router";
import { toast } from "sonner";

import { Field } from "@/components/shared/field";
import { Notice } from "@/components/shared/notice";
import { SubmitButton } from "@/components/shared/submit-button";
import { Textarea } from "@/components/ui/textarea";
import { useRoute } from "@/features/routing/api";
import { cn } from "@/lib/utils";
import { toApiError } from "@/services/api-client";
import { formatDistance, formatDuration } from "@/utils/format";

import { usePlaceOrder } from "./api";
import { StopCard } from "./stop-card";
import { EMPTY_STOP, FIELD_OF, type OrderFields, orderSchema, toNewOrder } from "./stops-form";
import { StopsMap } from "./stops-map";
import { useStops } from "./use-stops";

/** These two mean that no rider could ever drive this way, so the order would be stuck. */
const IMPOSSIBLE: Record<string, string> = {
    outside_service_area: "One of the places is outside the area where TrackPulse riders drive.",
    route_not_found: "There is no road between these two places.",
};

export function Component() {
    const navigate = useNavigate();
    const placeOrder = usePlaceOrder();
    const [problem, setProblem] = useState<string | null>(null);
    const form = useForm<OrderFields>({
        resolver: zodResolver(orderSchema),
        defaultValues: { pickup: EMPTY_STOP, dropoff: EMPTY_STOP, description: "", delivery_instructions: "" },
    });
    const { errors } = form.formState;
    const stops = useStops(form);
    const { pickup, dropoff } = stops.stops;
    const route = useRoute(pickup.point, dropoff.point, { keepPrevious: true });
    const complete = Boolean(pickup.point && dropoff.point);
    const impossible = complete && route.error ? IMPOSSIBLE[toApiError(route.error).code] : undefined;

    const submit = form.handleSubmit(async (fields) => {
        setProblem(null);
        try {
            const order = await placeOrder.mutateAsync(toNewOrder(fields));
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
    }, (invalid) => {
        // Open the stop that is still missing something.
        const first = invalid.pickup ? "pickup" : invalid.dropoff ? "dropoff" : null;
        if (first) {
            stops.activate(first);
        }
    });

    return (
        <div className="flex flex-col lg:h-full lg:flex-row">
            <form onSubmit={submit} noValidate className="order-2 flex flex-col border-t bg-card lg:order-1 lg:min-h-0 lg:max-w-md lg:basis-md lg:border-t-0 lg:border-r">
                <div className="flex-1 space-y-4 p-4 sm:p-5 lg:overflow-y-auto">
                    <div>
                        <h1 className="text-xl font-semibold">New order</h1>
                        <p className="mt-0.5 text-muted-foreground">Where should a rider pick up the parcel, and where does it go?</p>
                    </div>
                    {problem ? <Notice tone="danger">{problem}</Notice> : null}
                    <StopCard kind="pickup" stops={stops} error={errors.pickup?.address?.message} />
                    <StopCard kind="dropoff" stops={stops} error={errors.dropoff?.address?.message} />
                    <div className="space-y-4 border-t pt-4">
                        <Field label="What are you sending?" optional error={errors.description?.message}>
                            {(control) => <Textarea {...control} {...form.register("description")} rows={2} maxLength={2000} placeholder="Documents, a small box …" />}
                        </Field>
                        <Field label="Instructions for the rider" optional error={errors.delivery_instructions?.message}>
                            {(control) => <Textarea {...control} {...form.register("delivery_instructions")} rows={2} maxLength={2000} placeholder="Ring twice, use the side entrance …" />}
                        </Field>
                    </div>
                </div>

                <div className="space-y-3 border-t p-4 sm:px-5">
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
                    <SubmitButton busy={placeOrder.isPending} disabled={Boolean(impossible)} size="lg" className="w-full">Place order</SubmitButton>
                    <p className="text-center text-xs text-muted-foreground">The drive is an estimate. It starts once a rider has the parcel.</p>
                </div>
            </form>
            <StopsMap stops={stops} route={route.data && complete && !impossible ? route.data.points : null} />
        </div>
    );
}
