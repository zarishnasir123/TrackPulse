import { type ColumnDef, flexRender, getCoreRowModel, type SortingState, useReactTable } from "@tanstack/react-table";
import { ArrowDown, ArrowUp, ChevronsUpDown } from "lucide-react";
import type { ReactNode } from "react";

import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { cn } from "@/lib/utils";

declare module "@tanstack/react-table" {
    // eslint-disable-next-line @typescript-eslint/no-unused-vars
    interface ColumnMeta<TData, TValue> {
        className?: string;
    }
}

interface DataTableProps<Row> {
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    columns: ColumnDef<Row, any>[];
    rows: Row[];
    rowKey: (row: Row) => string | number;
    loading?: boolean;
    /** IDs of the columns that the server can sort by. */
    sortable?: string[];
    /** The value the API expects, such as "-created_at". */
    ordering?: string;
    onOrdering?: (ordering: string) => void;
    onOpen?: (row: Row) => void;
    openLabel?: (row: Row) => string;
    empty: ReactNode;
    /** The shown rows belong to the previous page or filter while the next ones are loading. */
    stale?: boolean;
}

/** A table whose rows, order and pages come from the server. It never sorts or filters by itself. */
export function DataTable<Row>({
    columns, rows, rowKey, loading = false, sortable = [], ordering, onOrdering, onOpen, openLabel, empty, stale = false,
}: DataTableProps<Row>) {
    const sorting: SortingState = ordering ? [{ id: ordering.replace(/^-/, ""), desc: ordering.startsWith("-") }] : [];
    const table = useReactTable({
        data: rows,
        columns,
        state: { sorting },
        manualSorting: true,
        manualPagination: true,
        getRowId: (row) => String(rowKey(row)),
        getCoreRowModel: getCoreRowModel(),
    });

    if (!loading && rows.length === 0) {
        return <>{empty}</>;
    }
    return (
        <Table className={cn("transition-opacity", stale && "opacity-60")}>
            <TableHeader>
                {table.getHeaderGroups().map((group) => (
                    <TableRow key={group.id} className="hover:bg-transparent">
                        {group.headers.map((header) => {
                            const title = flexRender(header.column.columnDef.header, header.getContext());
                            const { id } = header.column;
                            const direction = sorting[0]?.id === id ? (sorting[0].desc ? "descending" : "ascending") : "none";
                            const canSort = sortable.includes(id);
                            const Icon = { descending: ArrowDown, ascending: ArrowUp, none: ChevronsUpDown }[direction];
                            return (
                                <TableHead
                                    key={header.id}
                                    aria-sort={canSort ? direction : undefined}
                                    className={cn(
                                        "h-9 px-4 text-xs font-medium text-muted-foreground", header.column.columnDef.meta?.className,
                                    )}
                                >
                                    {canSort ? (
                                        <button
                                            type="button"
                                            className="-ml-1.5 inline-flex items-center gap-1 rounded-sm px-1.5 py-1 hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
                                            onClick={() => onOrdering?.(direction === "descending" ? id : `-${id}`)}
                                        >
                                            {title}
                                            <Icon className={cn("size-3.5", direction === "none" && "opacity-50")} aria-hidden="true" />
                                        </button>
                                    ) : title}
                                </TableHead>
                            );
                        })}
                    </TableRow>
                ))}
            </TableHeader>
            <TableBody>
                {loading
                    ? Array.from({ length: 8 }, (_, row) => (
                        <TableRow key={row} className="hover:bg-transparent">
                            {columns.map((_column, cell) => (
                                <TableCell key={cell} className="px-4"><Skeleton className="h-5 w-full max-w-36" /></TableCell>
                            ))}
                        </TableRow>
                    ))
                    : table.getRowModel().rows.map((row) => (
                        <TableRow
                            key={row.id}
                            className={cn(onOpen && "cursor-pointer focus-visible:bg-accent/60 focus-visible:outline-none")}
                            tabIndex={onOpen ? 0 : undefined}
                            aria-label={onOpen ? openLabel?.(row.original) : undefined}
                            onClick={onOpen ? () => onOpen(row.original) : undefined}
                            onKeyDown={onOpen ? (event) => {
                                if (event.key === "Enter" && event.target === event.currentTarget) {
                                    onOpen(row.original);
                                }
                            } : undefined}
                        >
                            {row.getVisibleCells().map((cell) => (
                                <TableCell key={cell.id} className={cn("px-4 py-2.5", cell.column.columnDef.meta?.className)}>
                                    {flexRender(cell.column.columnDef.cell, cell.getContext())}
                                </TableCell>
                            ))}
                        </TableRow>
                    ))}
            </TableBody>
        </Table>
    );
}
