import { formatPercent } from "@/utils/format";

/** One whole, split into a few parts. Every part has its colour, its name and its number. */
export function SegmentedBar({ parts, label }: { parts: { name: string; value: number; color: string }[]; label: string }) {
    const total = parts.reduce((sum, part) => sum + part.value, 0);
    const present = parts.filter((part) => part.value > 0);
    return (
        <div className="space-y-3">
            <div className="flex h-3 gap-0.5 overflow-hidden rounded-full" role="img" aria-label={`${label}: ${present.map((part) => `${part.name} ${part.value}`).join(", ")}`}>
                {present.map(({ name, value, color }) => <span key={name} className="h-full rounded-[3px]" style={{ flexGrow: value, backgroundColor: color }} title={`${name}: ${value}`} />)}
            </div>
            <ul className="space-y-1.5">
                {parts.map(({ name, value, color }) => (
                    <li key={name} className="flex items-center gap-2">
                        <span className="size-2.5 rounded-[3px]" style={{ backgroundColor: color }} aria-hidden="true" />
                        <span className="flex-1">{name}</span>
                        <span className="font-medium tabular-nums">{value}</span>
                        <span className="w-14 text-right text-muted-foreground tabular-nums">{formatPercent(value, total)}</span>
                    </li>
                ))}
            </ul>
        </div>
    );
}
