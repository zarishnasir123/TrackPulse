import { ShieldCheck } from "lucide-react";
import { Link } from "react-router";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/shared/confirm-dialog";
import { ListError } from "@/components/shared/list-error";
import { Page, Panel } from "@/components/shared/page";
import { Pagination } from "@/components/shared/pagination";
import { Segmented } from "@/components/shared/segmented";
import { EmptyState, ListSkeleton } from "@/components/shared/states";
import { ToneBadge } from "@/components/shared/status-badge";
import { Button } from "@/components/ui/button";
import { DELIVERY_STATUS, EXCEPTION_REASONS } from "@/features/delivery/status";
import { useListFilters } from "@/hooks/use-list-filters";
import type { DeliveryException, ExceptionAction } from "@/types/api";
import { formatMoment } from "@/utils/format";

import { resolveException, useExceptions } from "./api";

const PAGE_SIZE = 10;

const ACTIONS: Record<ExceptionAction, { label: string; done: string; detail: string }> = {
    REDISPATCH: { label: "Find another rider", done: "Given to another rider", detail: "The order goes back into the queue, and the current rider is released." },
    RESUME: { label: "Let the rider continue", done: "Rider continued", detail: "The same rider goes on where they stopped." },
    RETURN: { label: "Return the parcel", done: "Sent back", detail: "The rider brings the parcel back to the pickup." },
    CANCEL: { label: "Cancel the order", done: "Cancelled by the customer", detail: "The delivery ends." },
};

function ExceptionItem({ exception }: { exception: DeliveryException }) {
    const { id, order_id, reason_code, description, status_at_report, reported_at, reported_by_name, resolution_status, resolution_action, resolution_reason, resolved_at } = exception;
    const open = resolution_status === "OPEN";
    return (
        <li className="space-y-3 p-4">
            <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                    <p className="font-semibold">{EXCEPTION_REASONS[reason_code]}</p>
                    <p className="text-muted-foreground">
                        <Link to={`/dispatch/orders/${order_id}`} className="font-medium text-primary underline-offset-4 hover:underline">Order #{order_id}</Link>
                        {` · ${reported_by_name} · ${formatMoment(reported_at)} · was “${DELIVERY_STATUS[status_at_report].label}”`}
                    </p>
                </div>
                <ToneBadge tone={open ? "danger" : "neutral"}>{open ? "Open" : "Resolved"}</ToneBadge>
            </div>
            {description ? <p className="rounded-md bg-muted/70 px-3 py-2">{description}</p> : null}
            {open ? (
                <div className="flex flex-wrap gap-2">
                    {exception.available_actions.map((action, index) => (
                        <ConfirmDialog
                            key={action} title={`${ACTIONS[action].label}?`} confirmLabel={ACTIONS[action].label} reason={{ label: "Note", maxLength: 500 }}
                            onConfirm={async (reason) => {
                                await resolveException(id, action, reason);
                                toast.success(`Order #${order_id}: ${ACTIONS[action].done.toLowerCase()}`);
                            }}
                            trigger={<Button size="sm" variant={index === 0 ? "default" : "outline"}>{ACTIONS[action].label}</Button>}
                        >
                            {ACTIONS[action].detail}
                        </ConfirmDialog>
                    ))}
                </div>
            ) : (
                <p className="text-muted-foreground">
                    {resolution_action ? ACTIONS[resolution_action].done : "Resolved"}{resolved_at ? `, ${formatMoment(resolved_at)}` : null}
                    {resolution_reason ? <span className="block text-foreground">“{resolution_reason}”</span> : null}
                </p>
            )}
        </li>
    );
}

export function Component() {
    const { page, get, change } = useListFilters();
    const status = get("status") === "RESOLVED" ? "RESOLVED" : "OPEN";
    const exceptions = useExceptions({ page, page_size: PAGE_SIZE, status });
    return (
        <Page title="Exceptions" description="Riders reported a problem. The delivery waits for your decision." className="max-w-4xl">
            <Panel toolbar={(
                <Segmented
                    label="Problems" value={status} onChange={(value) => change({ status: value === "OPEN" ? null : value })}
                    options={[{ value: "OPEN", label: "Open" }, { value: "RESOLVED", label: "Resolved" }]}
                />
            )}>
                {exceptions.isPending ? <ListSkeleton rows={4} /> : exceptions.isError ? (
                    <ListError error={exceptions.error} onRetry={() => exceptions.refetch()} onFirstPage={() => change({ page: 1 })} />
                ) : exceptions.data.count === 0 ? (
                    <EmptyState icon={ShieldCheck} title={status === "OPEN" ? "No open problems" : "Nothing has been resolved yet"}>
                        {status === "OPEN" ? "All deliveries are running without a reported problem." : undefined}
                    </EmptyState>
                ) : (
                    <>
                        <ul className="divide-y">{exceptions.data.results.map((exception) => <ExceptionItem key={exception.id} exception={exception} />)}</ul>
                        {exceptions.data.count > PAGE_SIZE ? (
                            <Pagination page={page} pageSize={PAGE_SIZE} count={exceptions.data.count} onPage={(next) => change({ page: next })} noun="problems" />
                        ) : null}
                    </>
                )}
            </Panel>
        </Page>
    );
}
