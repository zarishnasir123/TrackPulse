import type { ReactNode } from "react";

import { cn } from "@/lib/utils";

/** The frame of every page that scrolls. Pages with a full-size map build their own. */
export function Page({ title, description, actions, children, className }: {
    title: string;
    description?: ReactNode;
    actions?: ReactNode;
    children: ReactNode;
    className?: string;
}) {
    return (
        <div className={cn("mx-auto w-full max-w-[1400px] space-y-5 p-4 sm:p-6", className)}>
            <div className="flex flex-wrap items-start justify-between gap-x-6 gap-y-3">
                <div>
                    <h1 className="text-xl font-semibold">{title}</h1>
                    {description ? <p className="mt-0.5 text-muted-foreground">{description}</p> : null}
                </div>
                {actions ? <div className="flex flex-wrap items-center gap-2">{actions}</div> : null}
            </div>
            {children}
        </div>
    );
}

export function Panel({ title, description, toolbar, actions, children, className, bodyClassName }: {
    title?: string;
    description?: ReactNode;
    /** Controls in place of a title, such as the search of a list. */
    toolbar?: ReactNode;
    actions?: ReactNode;
    children: ReactNode;
    className?: string;
    bodyClassName?: string;
}) {
    return (
        <section className={cn("flex min-w-0 flex-col rounded-lg border bg-card shadow-xs", className)}>
            {title || toolbar || actions ? (
                <header className="flex min-h-12 flex-wrap items-center justify-between gap-x-4 gap-y-2 border-b px-4 py-2.5">
                    <div className="min-w-0">
                        {title ? <h2 className="text-sm font-semibold">{title}</h2> : null}
                        {description ? <p className="text-xs text-muted-foreground">{description}</p> : null}
                        {toolbar}
                    </div>
                    {actions ? <div className="flex items-center gap-2">{actions}</div> : null}
                </header>
            ) : null}
            <div className={cn("min-h-0 flex-1", bodyClassName)}>{children}</div>
        </section>
    );
}

/** One fact with its name, for detail panels. */
export function Fact({ label, children, className }: { label: string; children: ReactNode; className?: string }) {
    return (
        <div className={cn("min-w-0", className)}>
            <dt className="text-xs text-muted-foreground">{label}</dt>
            <dd className="mt-0.5 font-medium break-words">{children}</dd>
        </div>
    );
}
