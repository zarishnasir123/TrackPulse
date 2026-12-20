import { Bike, Clock3 } from "lucide-react";
import { AnimatePresence, LazyMotion, MotionConfig } from "motion/react";
import * as m from "motion/react-m";
import { useEffect, useEffectEvent, useState } from "react";
import { useNavigate } from "react-router";
import { toast } from "sonner";

import { queryClient } from "@/app/query-client";
import { ConfirmDialog } from "@/components/shared/confirm-dialog";
import { Notice } from "@/components/shared/notice";
import { SubmitButton } from "@/components/shared/submit-button";
import { Button } from "@/components/ui/button";
import { StopsList } from "@/features/delivery/stops-list";
import { useNow } from "@/hooks/use-now";
import { cn } from "@/lib/utils";
import { ApiError, errorText, toApiError } from "@/services/api-client";
import { keys } from "@/services/query-keys";
import { formatDistance, formatDuration } from "@/utils/format";

import { acceptOffer, type OpenOffer, rejectOffer, useActiveOffer } from "./api";

const loadAnimation = () => import("motion/react").then((module) => module.domAnimation);

const REFUSALS: Record<string, string> = {
    offer_expired: "The time for this offer is over.",
    reservation_expired: "The time for this offer is over.",
    dispatch_deadline_expired: "The search for a rider has already ended.",
    rider_has_active_delivery: "You already have a delivery.",
    rider_not_eligible: "You can't take it right now. Check that you are online and that your GPS is on.",
    delivery_not_dispatchable: "The customer has cancelled this order.",
};

function refusal(error: unknown) {
    return REFUSALS[toApiError(error).code] ?? errorText(error);
}

function OfferCard({ offer, onOver }: { offer: OpenOffer; onOver: () => void }) {
    const navigate = useNavigate();
    const now = useNow(250);
    const [busy, setBusy] = useState(false);
    const [problem, setProblem] = useState<string | null>(null);
    const left = Math.max(0, offer.deadline - now);
    const total = Math.max(1, Date.parse(offer.expires_at) - Date.parse(offer.offered_at));
    const seconds = Math.ceil(left / 1000);
    const urgent = left < 10_000;
    const over = left === 0;
    const end = useEffectEvent(onOver);
    useEffect(() => {
        if (over) {
            end();
        }
    }, [over]);

    const accept = async () => {
        setBusy(true);
        setProblem(null);
        try {
            await acceptOffer(offer.id);
            toast.success(`Order #${offer.order_id} is yours`);
            void navigate("/rider/delivery");
        } catch (error) {
            setProblem(refusal(error));
            setBusy(false);
        }
    };

    return (
        <section aria-label="New delivery offer" className="overflow-hidden rounded-xl border bg-popover shadow-lg">
            <div className="h-1.5 bg-muted" role="progressbar" aria-label="Time left" aria-valuemin={0} aria-valuemax={Math.round(total / 1000)} aria-valuenow={seconds}>
                <div
                    className={cn("h-full origin-left transition-transform duration-300 ease-linear", urgent ? "bg-warning" : "bg-primary")}
                    style={{ transform: `scaleX(${Math.min(1, left / total)})` }}
                />
            </div>
            <div className="space-y-4 p-4">
                <div className="flex items-start justify-between gap-3">
                    <div role="status">
                        <h2 className="text-base font-semibold">New offer</h2>
                        <p className="text-muted-foreground">Order #{offer.order_id}</p>
                    </div>
                    <p className={cn("font-display text-2xl font-bold tabular-nums", urgent && "text-warning")} aria-hidden="true">
                        {seconds < 100 ? <>{seconds}<span className="text-sm font-medium"> s</span></>
                            : `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`}
                    </p>
                </div>
                <div className="flex flex-wrap gap-x-5 gap-y-1 text-muted-foreground">
                    <span className="inline-flex items-center gap-1.5">
                        <Bike className="size-4" aria-hidden="true" />
                        <span><b className="font-semibold text-foreground">{formatDistance(offer.pickup_distance_km)}</b> to the pickup</span>
                    </span>
                    <span className="inline-flex items-center gap-1.5">
                        <Clock3 className="size-4" aria-hidden="true" /> about {formatDuration(Math.max(60, offer.estimated_duration_seconds))}
                    </span>
                </div>
                {offer.pickup && offer.dropoff ? <StopsList pickup={offer.pickup.address} dropoff={offer.dropoff.address} /> : null}
                {problem ? <Notice tone="danger">{problem}</Notice> : null}
                <div className="grid grid-cols-[1fr_2fr] gap-2">
                    <ConfirmDialog
                        title="Reject this offer?" confirmLabel="Reject" destructive reason={{ label: "Reason", maxLength: 255 }}
                        onConfirm={(reason) => rejectOffer(offer.id, reason).catch((error: unknown) => {
                            throw new ApiError(409, "offer_refused", refusal(error));
                        })}
                        trigger={<Button variant="outline" size="lg" className="h-12" disabled={busy || over}>Reject</Button>}
                    >
                        The order goes to the next rider at once.
                    </ConfirmDialog>
                    <SubmitButton type="button" size="lg" className="h-12" busy={busy} disabled={over} onClick={() => void accept()}>Accept</SubmitButton>
                </div>
            </div>
        </section>
    );
}

/** Offers end after half a minute, so they appear on top of every rider page. */
export function OfferSheet({ enabled }: { enabled: boolean }) {
    const { data, refetch } = useActiveOffer(enabled);
    const offer = enabled ? (data ?? null) : null;
    const offerId = offer?.id;

    useEffect(() => {
        if (!offerId) {
            return;
        }
        navigator.vibrate?.([200, 100, 200]);
        return () => {
            // Accepted, rejected, expired or withdrawn: the rider is not reserved any more.
            void queryClient.invalidateQueries({ queryKey: keys.riderProfile });
        };
    }, [offerId]);

    return (
        <LazyMotion features={loadAnimation} strict>
            <MotionConfig reducedMotion="user">
                <AnimatePresence>
                    {offer ? (
                        <m.div
                            key={offer.id}
                            initial={{ opacity: 0, y: 48 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: 24 }}
                            transition={{ type: "spring", stiffness: 420, damping: 36 }}
                            className="fixed inset-x-3 bottom-[calc(4.25rem+env(safe-area-inset-bottom))] z-30 mx-auto max-w-md lg:right-6 lg:bottom-6 lg:left-auto lg:w-[26rem]"
                        >
                            <OfferCard offer={offer} onOver={() => void refetch()} />
                        </m.div>
                    ) : null}
                </AnimatePresence>
            </MotionConfig>
        </LazyMotion>
    );
}
