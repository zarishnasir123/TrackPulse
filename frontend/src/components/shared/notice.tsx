import { CircleCheck, Info, type LucideIcon, TriangleAlert } from "lucide-react";
import type { ReactNode } from "react";

import { cn } from "@/lib/utils";

type NoticeTone = "info" | "success" | "warning" | "danger";

const TONES: Record<NoticeTone, { icon: LucideIcon; style: string }> = {
    info: { icon: Info, style: "border-info/25 bg-info-soft text-info" },
    success: { icon: CircleCheck, style: "border-success/25 bg-success-soft text-success" },
    warning: { icon: TriangleAlert, style: "border-warning/25 bg-warning-soft text-warning" },
    danger: { icon: TriangleAlert, style: "border-danger/25 bg-danger-soft text-danger" },
};

/** A message inside a page that stays as long as its reason does. */
export function Notice({ tone, title, children, action, icon, className }: {
    tone: NoticeTone;
    title?: ReactNode;
    children?: ReactNode;
    action?: ReactNode;
    icon?: LucideIcon;
    className?: string;
}) {
    const { icon: defaultIcon, style } = TONES[tone];
    const Icon = icon ?? defaultIcon;
    return (
        <div
            role={tone === "danger" ? "alert" : "status"}
            className={cn("flex items-start gap-2.5 rounded-md border px-3 py-2.5 text-sm", style, className)}
        >
            <Icon className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
            <div className="min-w-0 flex-1">
                {title ? <p className="font-medium">{title}</p> : null}
                {children ? <div className={title ? "text-foreground/80" : undefined}>{children}</div> : null}
            </div>
            {action}
        </div>
    );
}
