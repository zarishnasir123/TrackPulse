import { CloudOff, type LucideIcon, RefreshCw } from "lucide-react";
import type { ReactNode } from "react";

import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { cn } from "@/lib/utils";
import { errorText } from "@/services/api-client";

export function EmptyState({ icon: Icon, title, children, action, className, page = false }: {
    icon: LucideIcon;
    title: string;
    /** It stands for the whole page, so its title is the title of the page. */
    page?: boolean;
    children?: ReactNode;
    action?: ReactNode;
    className?: string;
}) {
    return (
        <div className={cn("flex flex-col items-center justify-center px-6 py-12 text-center", className)}>
            <span className="mb-4 flex size-11 items-center justify-center rounded-lg border bg-muted/60 text-muted-foreground">
                <Icon className="size-5" aria-hidden="true" />
            </span>
            {page ? <h1 className="text-base font-semibold">{title}</h1> : <p className="font-medium">{title}</p>}
            {children ? <p className="mt-1 max-w-sm text-muted-foreground">{children}</p> : null}
            {action ? <div className="mt-5">{action}</div> : null}
        </div>
    );
}

export function ErrorState({ error, onRetry, title = "This couldn't be loaded", className }: {
    error: unknown;
    onRetry?: () => void;
    title?: string;
    className?: string;
}) {
    return (
        <div role="alert" className={cn("flex flex-col items-center justify-center px-6 py-12 text-center", className)}>
            <span className="mb-4 flex size-11 items-center justify-center rounded-lg bg-danger-soft text-danger">
                <CloudOff className="size-5" aria-hidden="true" />
            </span>
            <p className="font-medium">{title}</p>
            <p className="mt-1 max-w-sm text-muted-foreground">{errorText(error)}</p>
            {onRetry ? (
                <Button variant="outline" size="sm" className="mt-5" onClick={onRetry}>
                    <RefreshCw /> Try again
                </Button>
            ) : null}
        </div>
    );
}

export function ListSkeleton({ rows = 5, className }: { rows?: number; className?: string }) {
    return (
        <div className={cn("space-y-3 p-4", className)} role="status" aria-label="Loading">
            {Array.from({ length: rows }, (_, row) => <Skeleton key={row} className="h-10 w-full" />)}
        </div>
    );
}
