import type { LucideIcon } from "lucide-react";
import type { ReactNode } from "react";
import { Link } from "react-router";

import { Skeleton } from "@/components/ui/skeleton";
import type { Tone } from "@/features/delivery/status";
import { cn } from "@/lib/utils";

const ICON_TONES: Record<Tone, string> = {
    neutral: "text-muted-foreground",
    info: "text-info",
    primary: "text-primary",
    warning: "text-warning",
    success: "text-success",
    danger: "text-danger",
};

/** One number that matters. With a link the whole card leads to the details behind it. */
export function MetricCard({ label, value, hint, icon: Icon, tone = "neutral", to, loading = false, className }: {
    label: string;
    value: ReactNode;
    hint?: ReactNode;
    icon: LucideIcon;
    tone?: Tone;
    to?: string;
    loading?: boolean;
    className?: string;
}) {
    const content = (
        <>
            <div className="flex items-center justify-between gap-2 text-muted-foreground">
                <span className="truncate text-xs font-medium">{label}</span>
                <Icon className={cn("hidden size-4 shrink-0 @[8.5rem]:block", ICON_TONES[tone])} aria-hidden="true" />
            </div>
            {loading ? (
                <Skeleton className="mt-2 h-7 w-16" />
            ) : (
                <p data-value className="mt-1.5 font-display text-2xl leading-8 font-semibold">{value}</p>
            )}
            {hint ? <p className="mt-0.5 truncate text-xs text-muted-foreground">{hint}</p> : null}
        </>
    );
    const style = cn("@container block min-w-0 rounded-lg border bg-card px-4 py-3 shadow-xs max-sm:px-3", className);
    return to ? (
        <Link
            to={to}
            data-metric={label}
            className={cn(
                style, "transition-colors hover:border-primary/40 focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none",
            )}
        >
            {content}
        </Link>
    ) : (
        <div data-metric={label} className={style}>{content}</div>
    );
}
