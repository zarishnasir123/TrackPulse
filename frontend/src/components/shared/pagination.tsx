import { ChevronLeft, ChevronRight } from "lucide-react";

import { Button } from "@/components/ui/button";

/** Page controls for lists that the server cuts into pages. */
export function Pagination({ page, pageSize, count, onPage, noun = "results" }: {
    page: number;
    pageSize: number;
    count: number;
    onPage: (page: number) => void;
    noun?: string;
}) {
    const pages = Math.max(1, Math.ceil(count / pageSize));
    const first = count === 0 ? 0 : (page - 1) * pageSize + 1;
    return (
        <nav className="flex flex-wrap items-center justify-between gap-3 border-t px-4 py-2.5" aria-label="Pages">
            <p className="text-xs text-muted-foreground tabular-nums">
                {first}–{Math.min(page * pageSize, count)} of {count.toLocaleString()} {noun}
            </p>
            <div className="flex items-center gap-1.5">
                <Button
                    variant="outline" size="icon" className="size-8" disabled={page <= 1}
                    onClick={() => onPage(page - 1)} aria-label="Previous page"
                >
                    <ChevronLeft />
                </Button>
                <span className="px-1.5 text-xs tabular-nums">{page} / {pages}</span>
                <Button
                    variant="outline" size="icon" className="size-8" disabled={page >= pages}
                    onClick={() => onPage(page + 1)} aria-label="Next page"
                >
                    <ChevronRight />
                </Button>
            </div>
        </nav>
    );
}
