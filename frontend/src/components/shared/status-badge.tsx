import type { LucideIcon } from "lucide-react";
import type { ReactNode } from "react";

import { AVAILABILITY, DELIVERY_STATUS, JOB_STATUS, OFFER_STATUS, type Tone } from "@/features/delivery/status";
import { cn } from "@/lib/utils";
import type { Availability, DeliveryStatus, JobStatus, OfferStatus } from "@/types/api";

const TONES: Record<Tone, string> = {
    neutral: "bg-neutral-soft text-muted-foreground",
    info: "bg-info-soft text-info",
    primary: "bg-accent text-accent-foreground",
    warning: "bg-warning-soft text-warning",
    success: "bg-success-soft text-success",
    danger: "bg-danger-soft text-danger",
};

const DOTS: Record<Tone, string> = {
    neutral: "bg-muted-foreground/60",
    info: "bg-info",
    primary: "bg-primary",
    warning: "bg-warning",
    success: "bg-success",
    danger: "bg-danger",
};

export function ToneBadge({ tone, icon: Icon, children, className }: {
    tone: Tone;
    icon?: LucideIcon;
    children: ReactNode;
    className?: string;
}) {
    return (
        <span className={cn(
            "inline-flex h-6 items-center gap-1.5 rounded-md px-2 text-xs font-medium whitespace-nowrap", TONES[tone], className,
        )}>
            {Icon ? <Icon className="size-3.5 shrink-0" aria-hidden="true" /> : null}
            {children}
        </span>
    );
}

export function StatusDot({ tone, pulse = false, className }: { tone: Tone; pulse?: boolean; className?: string }) {
    return (
        <span className={cn("relative flex size-2 shrink-0", className)} aria-hidden="true">
            {pulse ? <span className={cn("absolute inset-0 animate-ping rounded-full opacity-60", DOTS[tone])} /> : null}
            <span className={cn("relative size-2 rounded-full", DOTS[tone])} />
        </span>
    );
}

export function DeliveryBadge({ status, className }: { status: DeliveryStatus; className?: string }) {
    const { label, tone, icon } = DELIVERY_STATUS[status];
    return <ToneBadge tone={tone} icon={icon} className={className}>{label}</ToneBadge>;
}

export function JobBadge({ status }: { status: JobStatus }) {
    const { label, tone, icon } = JOB_STATUS[status];
    return <ToneBadge tone={tone} icon={icon}>{label}</ToneBadge>;
}

export function OfferBadge({ status }: { status: OfferStatus }) {
    const { label, tone } = OFFER_STATUS[status];
    return <ToneBadge tone={tone}>{label}</ToneBadge>;
}

/** An offline rider keeps an availability in the backend, but what matters to people is "offline". */
export function AvailabilityBadge({ online, availability }: { online: boolean; availability: Availability }) {
    const { label, tone } = AVAILABILITY[online ? availability : "OFFLINE"];
    return (
        <span className="inline-flex items-center gap-2 text-sm whitespace-nowrap">
            <StatusDot tone={tone} />
            {label}
        </span>
    );
}
