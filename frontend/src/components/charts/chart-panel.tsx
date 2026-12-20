import type { EChartsCoreOption } from "echarts/core";
import { ChartNoAxesColumn, Table2 } from "lucide-react";
import { lazy, Suspense, useState } from "react";

import { Panel } from "@/components/shared/page";
import { EmptyState, ErrorState } from "@/components/shared/states";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { cn } from "@/lib/utils";

const Chart = lazy(() => import("./chart"));

export interface ChartTable {
    head: string[];
    rows: (string | number)[][];
}

/** A chart, the same numbers as a table, and everything that can happen before there are numbers. */
export function ChartPanel({ title, description, label, option, table, empty, loading, error, onRetry, stale = false, height = "h-64", className }: {
    title: string;
    description?: string;
    /** What somebody learns who cannot see the chart. */
    label: string;
    option: EChartsCoreOption;
    table: ChartTable;
    empty: boolean;
    loading: boolean;
    error: unknown;
    onRetry: () => void;
    /** Still the numbers of the previous period, while the new ones are loading. */
    stale?: boolean;
    height?: string;
    className?: string;
}) {
    const [asTable, setAsTable] = useState(false);
    const ready = !loading && !error && !empty;
    return (
        <Panel
            title={title} description={description} className={className} bodyClassName="p-4"
            actions={ready ? (
                <Button variant="ghost" size="icon-sm" className="text-muted-foreground" aria-pressed={asTable} title={asTable ? "Show the chart" : "Show the numbers"} aria-label={asTable ? `Show “${title}” as a chart` : `Show “${title}” as a table`} onClick={() => setAsTable(!asTable)}>
                    {asTable ? <ChartNoAxesColumn /> : <Table2 />}
                </Button>
            ) : null}
        >
            {loading ? <Skeleton className={height} /> : error ? <ErrorState error={error} onRetry={onRetry} className="py-8" /> : empty ? (
                <EmptyState icon={ChartNoAxesColumn} title="No data in these days" className="py-10">Choose a longer period to see more.</EmptyState>
            ) : asTable ? (
                <div className={cn("overflow-auto", height)} tabIndex={0} role="region" aria-label={`${title}, as a table`}>
                    <table className="w-full text-left text-xs">
                        <thead className="sticky top-0 bg-card">
                            <tr>{table.head.map((head, index) => <th key={head} scope="col" className={cn("border-b px-2 py-1.5 font-medium text-muted-foreground", index > 0 && "text-right")}>{head}</th>)}</tr>
                        </thead>
                        <tbody>
                            {table.rows.map((row) => (
                                <tr key={row[0]} className="border-b last:border-0">
                                    {row.map((cell, index) => index === 0
                                        ? <th key={index} scope="row" className="px-2 py-1.5 font-medium whitespace-nowrap">{cell}</th>
                                        : <td key={index} className="px-2 py-1.5 text-right tabular-nums">{cell}</td>)}
                                </tr>
                            ))}
                        </tbody>
                    </table>
                </div>
            ) : (
                <div className={cn("transition-opacity", stale && "opacity-50")}>
                    <Suspense fallback={<Skeleton className={height} />}><Chart option={option} label={label} className={height} /></Suspense>
                </div>
            )}
        </Panel>
    );
}
