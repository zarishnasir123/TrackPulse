import { RotateCcw, UserRoundSearch } from "lucide-react";
import { type ReactNode, useState } from "react";
import { Link } from "react-router";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/shared/confirm-dialog";
import { Notice } from "@/components/shared/notice";
import { Fact } from "@/components/shared/page";
import { ErrorState, ListSkeleton } from "@/components/shared/states";
import { JobBadge, OfferBadge, ToneBadge } from "@/components/shared/status-badge";
import { Button } from "@/components/ui/button";
import { Sheet, SheetContent, SheetDescription, SheetTitle } from "@/components/ui/sheet";
import { ATTEMPT_OUTCOME, DELIVERY_STATUS, FAILURE_REASONS, JOB_STATUS } from "@/features/delivery/status";
import type { DispatchAttempt, DispatchJobDetail } from "@/types/api";
import { formatDistance, formatDuration, formatExactTime, formatMoment, plural } from "@/utils/format";

import { retryJob, useCandidates, useJob, useJobAttempts } from "./api";
import { JobTiming } from "./job-timing";

const inWords = (reason: string) => FAILURE_REASONS[reason] ?? reason;

function Section({ title, children }: { title: string; children: ReactNode }) {
    return (
        <section className="border-t px-5 py-4">
            <h3 className="mb-3 text-sm font-semibold">{title}</h3>
            {children}
        </section>
    );
}

function Attempts({ attempts }: { attempts: DispatchAttempt[] }) {
    if (attempts.length === 0) {
        return <p className="text-muted-foreground">No search has started yet.</p>;
    }
    return (
        <ol className="space-y-3">
            {[...attempts].reverse().map((attempt) => {
                const { label, tone } = ATTEMPT_OUTCOME[attempt.outcome];
                return (
                    <li key={attempt.id} className="rounded-md border px-3 py-2.5">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                            <p className="font-medium">Search {attempt.attempt_number}</p>
                            <ToneBadge tone={tone}>{label}</ToneBadge>
                        </div>
                        <p className="mt-1 text-xs text-muted-foreground">
                            {formatExactTime(attempt.started_at)}
                            {attempt.completed_at
                                ? ` · took ${formatDuration((Date.parse(attempt.completed_at) - Date.parse(attempt.started_at)) / 1000)}` : " · still running"}
                        </p>
                        {attempt.search_history.length > 0 ? (
                            <p className="mt-1 text-xs text-muted-foreground">
                                {attempt.search_history.map(({ radius, candidates_found }) => `${radius} km: ${plural(candidates_found, "rider")}`).join(" · ")}
                            </p>
                        ) : null}
                        {attempt.failure_reason ? <p className="mt-1.5">{inWords(attempt.failure_reason)}</p> : null}
                    </li>
                );
            })}
        </ol>
    );
}

function Offers({ offers }: { offers: DispatchJobDetail["offers"] }) {
    if (offers.length === 0) {
        return <p className="text-muted-foreground">No rider has been asked yet.</p>;
    }
    return (
        <ul className="divide-y rounded-md border">
            {offers.map((offer) => (
                <li key={offer.id} className="px-3 py-2.5">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                        <p className="font-medium">{offer.rider_name}</p>
                        <OfferBadge status={offer.status} />
                    </div>
                    <p className="mt-0.5 text-xs text-muted-foreground">
                        Asked {formatMoment(offer.offered_at)}
                        {offer.responded_at
                            ? ` · answered after ${formatDuration(Math.max(0, (Date.parse(offer.responded_at) - Date.parse(offer.offered_at)) / 1000))}` : null}
                    </p>
                    {offer.rejection_reason ? <p className="mt-1">“{offer.rejection_reason}”</p> : null}
                </li>
            ))}
        </ul>
    );
}

function Candidates({ deliveryId }: { deliveryId: number }) {
    const [asked, setAsked] = useState(false);
    const result = useCandidates(deliveryId, asked);
    if (!asked) {
        return (
            <div className="space-y-2">
                <p className="text-muted-foreground">See which free riders with a current GPS position are close to the pickup. This only looks, it asks nobody.</p>
                <Button variant="outline" size="sm" onClick={() => setAsked(true)}><UserRoundSearch /> Look for riders now</Button>
            </div>
        );
    }
    if (result.isPending) {
        return <ListSkeleton rows={2} className="p-0" />;
    }
    if (result.isError) {
        return <ErrorState error={result.error} onRetry={() => result.refetch()} className="py-4" />;
    }
    const { candidates } = result.data;
    return (
        <div className="space-y-3">
            {candidates.length === 0 ? <p>No free rider is in range right now.</p> : (
                <ol className="divide-y rounded-md border">
                    {candidates.map((candidate, index) => (
                        <li key={candidate.rider_id} className="flex items-center justify-between gap-3 px-3 py-2.5">
                            <p className="font-medium"><span className="mr-2 text-muted-foreground tabular-nums">{index + 1}</span>{candidate.username}</p>
                            <p className="text-muted-foreground">{formatDistance(candidate.distance_km)} · {formatDuration(Math.max(60, candidate.estimated_duration_seconds))}</p>
                        </li>
                    ))}
                </ol>
            )}
            <Button variant="outline" size="sm" disabled={result.isFetching} onClick={() => void result.refetch()}><UserRoundSearch /> Look again</Button>
        </div>
    );
}

function JobDetails({ jobId }: { jobId: number }) {
    const detail = useJob(jobId);
    const attempts = useJobAttempts(jobId);
    if (detail.isPending) {
        return <ListSkeleton rows={7} className="p-5" />;
    }
    if (detail.isError) {
        return <ErrorState error={detail.error} onRetry={() => detail.refetch()} className="py-16" />;
    }
    const { job, offers, last_intervention } = detail.data;
    const open = !["ASSIGNED", "CANCELLED"].includes(job.status);
    const reason = attempts.data?.findLast((attempt) => attempt.failure_reason)?.failure_reason;

    return (
        <>
            <div className="min-h-0 flex-1 overflow-y-auto">
                <div className="space-y-4 px-5 pb-5">
                    <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
                        <JobBadge status={job.status} />
                        <span className="text-muted-foreground"><JobTiming job={job} /></span>
                    </div>
                    {job.status === "ESCALATED" ? (
                        <Notice tone="danger" title="This delivery needs you">
                            {reason ? inWords(reason) : "No rider accepted in time."}{" "}
                            Start the search again when riders are available.
                        </Notice>
                    ) : <p className="text-muted-foreground">{JOB_STATUS[job.status].detail}</p>}
                    <dl className="grid grid-cols-2 gap-4">
                        <Fact label="Order"><Link to={`/dispatch/orders/${job.order_id}`} className="text-primary underline-offset-4 hover:underline">#{job.order_id}</Link></Fact>
                        <Fact label="Delivery">{DELIVERY_STATUS[job.delivery_status].label}</Fact>
                        <Fact label="Searches so far">{job.attempt_count}</Fact>
                        <Fact label="Started by">{job.mode === "MANUAL" ? "A dispatcher" : "The system"}</Fact>
                        <Fact label="Created">{formatMoment(job.created_at)}</Fact>
                        <Fact label="Deadline">{formatMoment(job.deadline_at)}</Fact>
                        {job.selected_rider ? (
                            <Fact label={job.status === "ASSIGNED" ? "Assigned rider" : "Asked rider"} className="col-span-2">
                                {job.selected_rider.name}
                                {job.selected_rider.estimated_pickup_minutes !== null
                                    ? <span className="font-normal text-muted-foreground">, about {formatDuration(Math.max(60, job.selected_rider.estimated_pickup_minutes * 60))} to the pickup</span> : null}
                            </Fact>
                        ) : null}
                    </dl>
                </div>
                {last_intervention ? (
                    <Section title="Last restart by a dispatcher">
                        <p>“{last_intervention.reason}”</p>
                        <p className="mt-1 text-xs text-muted-foreground">{formatMoment(last_intervention.created_at)}</p>
                    </Section>
                ) : null}
                <Section title="Offers"><Offers offers={offers} /></Section>
                <Section title="Searches">
                    {attempts.isPending ? <ListSkeleton rows={2} className="p-0" />
                        : attempts.isError ? <ErrorState error={attempts.error} onRetry={() => attempts.refetch()} className="py-4" />
                            : <Attempts attempts={attempts.data} />}
                </Section>
                {open ? <Section title="Candidates"><Candidates deliveryId={job.delivery_id} /></Section> : null}
            </div>
            {job.status === "ESCALATED" ? (
                <div className="border-t p-4">
                    <ConfirmDialog
                        title={`Search again for order #${job.order_id}?`} confirmLabel="Start the search"
                        reason={{ label: "Why do you start it again?", maxLength: 500, required: true }}
                        onConfirm={async (text) => {
                            await retryJob(job.id, text);
                            toast.success(`The search for order #${job.order_id} has started again`);
                        }}
                        trigger={<Button className="w-full"><RotateCcw /> Search again</Button>}
                    >
                        The dispatch worker looks for the nearest free rider again, with a new deadline. Your reason is kept with the job.
                    </ConfirmDialog>
                </div>
            ) : null}
        </>
    );
}

/** Everything about one dispatch job. Claim tokens and leases of the workers are never part of the answer. */
export function JobSheet({ jobId, onClose }: { jobId: number | null; onClose: () => void }) {
    return (
        <Sheet open={jobId !== null} onOpenChange={(open) => open || onClose()}>
            <SheetContent className="w-full gap-0 bg-card p-0 sm:max-w-lg">
                <div className="px-5 pt-5 pb-3">
                    <SheetTitle className="text-base">Dispatch job {jobId}</SheetTitle>
                    <SheetDescription className="sr-only">State, searches and offers of this dispatch job</SheetDescription>
                </div>
                {jobId === null ? null : <JobDetails key={jobId} jobId={jobId} />}
            </SheetContent>
        </Sheet>
    );
}
