import { ArrowDownRight, ArrowUpRight, Minus } from "lucide-react";

import { cn } from "@/lib/utils";

/** The change against the period before. Whether more is better depends on the number. */
export function Delta({ now, before, better, points = false }: {
    now: number | null;
    before: number | null;
    better: "more" | "less";
    /** For shares: the difference in percentage points instead of a percentage of a percentage. */
    points?: boolean;
}) {
    if (now === null || before === null || (!points && before === 0)) {
        return <>No earlier data</>;
    }
    const change = points ? (now - before) * 100 : ((now - before) / before) * 100;
    const rounded = Math.round(change * 10) / 10;
    const Icon = rounded === 0 ? Minus : rounded > 0 ? ArrowUpRight : ArrowDownRight;
    const good = rounded === 0 ? null : (rounded > 0) === (better === "more");
    return (
        <span className="inline-flex items-center gap-1">
            <Icon className={cn("size-3.5", good === null ? undefined : good ? "text-success" : "text-danger")} aria-hidden="true" />
            <span className={cn("font-medium", good === null ? undefined : good ? "text-success" : "text-danger")}>
                {rounded > 0 ? "+" : ""}{rounded}{points ? " pts" : "%"}
            </span>
            {" vs. before"}
        </span>
    );
}
