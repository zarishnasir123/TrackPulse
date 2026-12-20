import { zodResolver } from "@hookform/resolvers/zod";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { useNavigate } from "react-router";
import { toast } from "sonner";
import { z } from "zod";

import { ConfirmDialog } from "@/components/shared/confirm-dialog";
import { Field } from "@/components/shared/field";
import { Notice } from "@/components/shared/notice";
import { SubmitButton } from "@/components/shared/submit-button";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { ApiError, errorText, toApiError } from "@/services/api-client";
import type { RiderAction, RiderDelivery } from "@/types/api";
import { formatDistance } from "@/utils/format";

import { type ActionDetails, reportStep } from "./api";
import { takeReading } from "./gps/gps";
import { GpsProblem } from "./gps/sources";

type Step = Exclude<RiderAction, "report-exception" | "complete" | "confirm-return">;

const STEPS: Record<Step, { label: string; hint: string }> = {
    "start-pickup": { label: "Drive to the pickup", hint: "The customer sees that you are on the way." },
    "arrive-pickup": { label: "I am at the pickup", hint: "Works within 100 metres of the pickup." },
    "confirm-pickup": { label: "I have the parcel", hint: "From now on the customer can't cancel any more." },
    "start-transit": { label: "Drive to the destination", hint: "The customer can follow you on the map." },
    "arrive-dropoff": { label: "I am at the destination", hint: "Works within 100 metres of the drop-off." },
    "start-return": { label: "Drive back to the pickup", hint: "A dispatcher has decided that the parcel goes back." },
};
/** The server checks for these steps where the rider is. */
const NEEDS_POSITION: ReadonlySet<RiderAction> = new Set(["arrive-pickup", "arrive-dropoff", "complete", "confirm-return"]);

const REFUSALS: Record<string, string> = {
    gps_location_missing: "Switch your GPS on first.",
    gps_location_stale: "Your last position is too old. Wait for a new one and try again.",
    gps_accuracy_insufficient: "Your GPS is not exact enough yet. Go outside and wait a moment.",
    verification_missing: "The customer has not opened their code yet. Ask them to press “Show my code”.",
    verification_expired: "This code has expired. Ask the customer for a new one.",
    verification_attempt_limit: "Too many wrong codes. Wait some minutes, or report a problem.",
    invalid_delivery_transition: "This step is not possible any more. The page now shows the current state.",
};

function refusal(error: unknown) {
    if (error instanceof GpsProblem) {
        return error.message;
    }
    const { code, fields } = toApiError(error);
    const distance = Number(fields.distance_meters?.[0]);
    if (/^outside_.+_geofence$/.test(code) && distance) {
        return `You are still ${formatDistance(distance / 1000)} away. Come within ${fields.allowed_radius_meters?.[0] ?? 100} metres.`;
    }
    if (code === "invalid_otp") {
        const left = Number(fields.remaining_attempts?.[0]);
        return `This code is wrong. ${left === 1 ? "One attempt is" : `${left} attempts are`} left.`;
    }
    return REFUSALS[code] ?? errorText(error);
}

/** Take a fresh GPS reading where it counts, and send the step. Errors come in words for the rider. */
async function send(delivery: RiderDelivery, action: RiderAction, details: ActionDetails = {}) {
    try {
        const reading = NEEDS_POSITION.has(action) ? await takeReading() : {};
        return await reportStep(delivery.id, action, { ...reading, ...details });
    } catch (error) {
        throw new ApiError(toApiError(error).status, toApiError(error).code, refusal(error));
    }
}

const codeSchema = z.object({ otp: z.string().regex(/^\d{6}$/, "The code has six digits.") });

function CompleteForm({ delivery }: { delivery: RiderDelivery }) {
    const navigate = useNavigate();
    const form = useForm({ resolver: zodResolver(codeSchema), defaultValues: { otp: "" } });
    const submit = form.handleSubmit(async ({ otp }) => {
        try {
            await send(delivery, "complete", { otp });
            toast.success(`Order #${delivery.order_id} is delivered`, { description: "Well done. You are free for the next offer." });
            void navigate("/rider");
        } catch (error) {
            form.resetField("otp");
            form.setError("otp", { message: errorText(error) }, { shouldFocus: true });
        }
    });
    return (
        <form onSubmit={submit} noValidate className="space-y-3">
            <Field label="Handover code" error={form.formState.errors.otp?.message} hint="The customer reads it to you when they have the parcel.">
                {(control) => (
                    <Input
                        {...control} {...form.register("otp")} inputMode="numeric" autoComplete="off" maxLength={6} placeholder="6 digits"
                        className="h-12 text-center font-display text-xl font-semibold tracking-[0.4em] placeholder:text-sm placeholder:font-normal placeholder:tracking-normal md:text-xl"
                    />
                )}
            </Field>
            <SubmitButton busy={form.formState.isSubmitting} size="lg" className="h-12 w-full">Complete the delivery</SubmitButton>
        </form>
    );
}

function ReturnButton({ delivery }: { delivery: RiderDelivery }) {
    const navigate = useNavigate();
    return (
        <ConfirmDialog
            title="Is the parcel back at the pickup?" confirmLabel="Yes, it is handed back"
            onConfirm={async () => {
                await send(delivery, "confirm-return", { handover_confirmed: true });
                toast.success(`Order #${delivery.order_id} is returned`);
                void navigate("/rider");
            }}
            trigger={<Button size="lg" className="h-12 w-full">Parcel handed back</Button>}
        >
            Confirm only when somebody has taken the parcel. The delivery ends with this step.
        </ConfirmDialog>
    );
}

function StepButton({ delivery, step }: { delivery: RiderDelivery; step: Step }) {
    const [busy, setBusy] = useState(false);
    const [problem, setProblem] = useState<string | null>(null);
    const { label, hint } = STEPS[step];
    const run = async () => {
        setBusy(true);
        setProblem(null);
        try {
            await send(delivery, step);
        } catch (error) {
            setProblem(errorText(error));
        } finally {
            setBusy(false);
        }
    };
    return (
        <div className="space-y-2">
            {problem ? <Notice tone="danger">{problem}</Notice> : null}
            <SubmitButton type="button" busy={busy} size="lg" className="h-12 w-full text-base" onClick={() => void run()}>{label}</SubmitButton>
            {problem ? null : <p className="text-center text-xs text-muted-foreground">{hint}</p>}
        </div>
    );
}

/** The one step that comes next. Which one that is says the server, not this page. */
export function NextStep({ delivery }: { delivery: RiderDelivery }) {
    const action = delivery.available_actions.find((each) => each !== "report-exception");
    switch (action) {
        case undefined:
            return <Notice tone="warning" title="Wait for the dispatcher">They know about the problem and decide how it goes on.</Notice>;
        case "complete":
            return <CompleteForm delivery={delivery} />;
        case "confirm-return":
            return <ReturnButton delivery={delivery} />;
        default:
            // With a key, an error of one step never stays on the screen for the next one.
            return <StepButton key={action} delivery={delivery} step={action} />;
    }
}
