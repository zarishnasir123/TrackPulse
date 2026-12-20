import { format, parseISO, subDays } from "date-fns";
import { CalendarDays } from "lucide-react";
import { useState } from "react";
import { useSearchParams } from "react-router";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { cn } from "@/lib/utils";

export interface Period {
    start: string;
    end: string;
}

const PRESETS = [7, 14, 30, 90];
const LONGEST_DAYS = 366;

const day = (date: Date) => format(date, "yyyy-MM-dd");
const lastDays = (count: number): Period => ({ start: day(subDays(new Date(), count - 1)), end: day(new Date()) });
const isDay = (text: string | null): text is string => /^\d{4}-\d{2}-\d{2}$/.test(text ?? "") && !Number.isNaN(Date.parse(text!));

/** The chosen days are part of the address, so a reload or a shared link shows the same numbers. */
// eslint-disable-next-line react-refresh/only-export-components
export function usePeriod(defaultDays = 30) {
    const [params, setParams] = useSearchParams();
    const start = params.get("start");
    const end = params.get("end");
    const period = isDay(start) && isDay(end) && start <= end ? { start, end } : lastDays(defaultDays);
    const setPeriod = (next: Period) => setParams((current) => {
        const changed = new URLSearchParams(current);
        changed.set("start", next.start);
        changed.set("end", next.end);
        return changed;
    }, { replace: true });
    return [period, setPeriod] as const;
}

export function PeriodPicker({ period, onChange }: { period: Period; onChange: (period: Period) => void }) {
    const [open, setOpen] = useState(false);
    const [draft, setDraft] = useState(period);
    const preset = PRESETS.find((days) => lastDays(days).start === period.start && lastDays(days).end === period.end);
    const days = (Date.parse(draft.end) - Date.parse(draft.start)) / 86_400_000 + 1;
    const shown = preset ? `Last ${preset} days`
        : `${format(parseISO(period.start), "d MMM yyyy")} – ${format(parseISO(period.end), "d MMM yyyy")}`;
    const problem = !(days >= 1) ? "The first day must be before the last one."
        : days > LONGEST_DAYS ? `Choose at most ${LONGEST_DAYS} days.` : null;

    const choose = (next: Period) => {
        onChange(next);
        setOpen(false);
    };

    return (
        <Popover open={open} onOpenChange={(next) => { setOpen(next); setDraft(period); }}>
            <PopoverTrigger asChild>
                <Button variant="outline" size="sm" className="h-9 bg-card" aria-label={`${shown}, choose other days`}>
                    <CalendarDays className="text-muted-foreground" />
                    {shown}
                </Button>
            </PopoverTrigger>
            <PopoverContent align="end" className="w-72 space-y-4 p-4">
                <div className="grid grid-cols-2 gap-2">
                    {PRESETS.map((count) => (
                        <Button
                            key={count} variant="outline" size="sm" aria-pressed={count === preset}
                            className={cn(count === preset && "border-primary bg-accent text-accent-foreground")}
                            onClick={() => choose(lastDays(count))}
                        >
                            Last {count} days
                        </Button>
                    ))}
                </div>
                <form
                    className="space-y-3 border-t pt-4"
                    onSubmit={(event) => {
                        event.preventDefault();
                        if (!problem) {
                            choose(draft);
                        }
                    }}
                >
                    {(["start", "end"] as const).map((name) => (
                        <div key={name} className="grid grid-cols-[3rem_1fr] items-center gap-2">
                            <Label htmlFor={`period-${name}`} className="text-muted-foreground">{name === "start" ? "From" : "To"}</Label>
                            <Input
                                id={`period-${name}`} type="date" required value={draft[name]} max={day(new Date())} className="h-8"
                                onChange={(event) => setDraft({ ...draft, [name]: event.target.value })}
                            />
                        </div>
                    ))}
                    {problem ? <p role="alert" className="text-xs text-danger">{problem}</p> : null}
                    <Button type="submit" size="sm" className="w-full" disabled={Boolean(problem)}>Show these days</Button>
                </form>
            </PopoverContent>
        </Popover>
    );
}
