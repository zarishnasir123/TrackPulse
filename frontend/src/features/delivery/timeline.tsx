import { cn } from "@/lib/utils";
import type { DeliveryStatus } from "@/types/api";
import { formatFullDate, formatMoment } from "@/utils/format";

import { DELIVERY_STATUS, FINISHED_STATUSES, MAIN_STEPS, type Tone } from "./status";

const DOTS: Record<Tone, string> = {
    neutral: "bg-muted-foreground text-card",
    info: "bg-info text-white dark:text-card",
    primary: "bg-primary text-primary-foreground",
    warning: "bg-warning text-white dark:text-card",
    success: "bg-success text-white dark:text-card",
    danger: "bg-danger text-white dark:text-card",
};

interface Step {
    new_status: DeliveryStatus;
    created_at: string;
    /** For example who did it. */
    note?: string;
}

/** Everything that happened to a delivery, and the steps that normally follow. */
export function Timeline({ steps, showNext = true, className }: { steps: Step[]; showNext?: boolean; className?: string }) {
    const latest = steps.at(-1)?.new_status;
    const reached = latest ? MAIN_STEPS.indexOf(latest) : -1;
    const next = showNext && latest && !FINISHED_STATUSES.has(latest) && reached >= 0 ? MAIN_STEPS.slice(reached + 1) : [];

    return (
        <ol className={cn("relative", className)}>
            {steps.map(({ new_status, created_at, note }, index) => {
                const { label, past = label, tone, icon: Icon } = DELIVERY_STATUS[new_status];
                const current = index === steps.length - 1;
                return (
                    <li key={`${new_status}-${created_at}`} className="relative flex gap-3 pb-4 last:pb-0" aria-current={current ? "step" : undefined}>
                        {current && next.length === 0 ? null : (
                            <span className="absolute top-6 bottom-0 left-3 w-px -translate-x-1/2 bg-border" aria-hidden="true" />
                        )}
                        <span className={cn(
                            "relative flex size-6 shrink-0 items-center justify-center rounded-full", current ? DOTS[tone] : "bg-muted text-muted-foreground",
                        )}>
                            <Icon className="size-3.5" aria-hidden="true" />
                        </span>
                        <div className="min-w-0 flex-1 pt-0.5">
                            <p className={cn(current ? "font-semibold" : "font-medium")}>{current ? label : past}</p>
                            <p className="text-xs text-muted-foreground">
                                <time dateTime={created_at} title={formatFullDate(created_at)}>{formatMoment(created_at)}</time>
                                {note ? ` · ${note}` : null}
                            </p>
                        </div>
                    </li>
                );
            })}
            {next.map((status, index) => (
                <li key={status} className="relative flex items-center gap-3 pb-2.5 text-muted-foreground last:pb-0">
                    {index === next.length - 1 ? null : (
                        <span className="absolute top-4 -bottom-1 left-3 w-px -translate-x-1/2 bg-border" aria-hidden="true" />
                    )}
                    <span className="flex size-6 shrink-0 items-center justify-center" aria-hidden="true">
                        <span className="relative size-2 rounded-full border-2 border-input bg-card" />
                    </span>
                    <span className="text-xs">{DELIVERY_STATUS[status].label}</span>
                </li>
            ))}
        </ol>
    );
}
