import { cn } from "@/lib/utils";

/** A map pin with a heartbeat: a place, and that it is alive. */
export function LogoMark({ className }: { className?: string }) {
    return (
        <svg viewBox="4 2 24 28" className={cn("h-7 w-6 shrink-0", className)} aria-hidden="true">
            <path
                d="M16 3C10.2 3 5.5 7.5 5.5 13.2c0 7.3 8 14.1 9.7 15.5.5.4 1.1.4 1.6 0 1.700-1.400 9.700-8.200 9.700-15.500C26.500 7.500 21.800 3 16 3Z"
                className="fill-sidebar-primary"
            />
            <path
                d="M8.800 13.800H12l2.100-4.700 3.800 8.700 2-4h3.300"
                fill="none"
                stroke="#101b2f"
                strokeWidth="2.1"
                strokeLinecap="round"
                strokeLinejoin="round"
            />
        </svg>
    );
}

export function Logo({ compact = false, className }: { compact?: boolean; className?: string }) {
    return (
        <span className={cn("flex items-center gap-2.5", className)}>
            <LogoMark />
            <span className={cn("font-display text-[17px] font-bold tracking-tight", compact && "sr-only")}>
                Track<span className="text-sidebar-primary">Pulse</span>
            </span>
        </span>
    );
}
