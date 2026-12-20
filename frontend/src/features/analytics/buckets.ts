import { addDays, format, parseISO } from "date-fns";

import type { AnalyticsDay } from "@/types/api";

const LONGEST_DAILY = 62;

export type Numbers = Omit<AnalyticsDay, "date">;

export interface Bucket extends Numbers {
    label: string;
}

const EMPTY: Numbers = {
    orders: 0, completed: 0, cancelled: 0, assignments: 0, delivery_seconds: 0, delivery_count: 0, dispatch_seconds: 0, dispatch_count: 0,
    cohort_orders: 0, cohort_delivered: 0, cohort_closed: 0, jobs: 0, jobs_assigned: 0, retries: 0, escalations: 0,
};
const NAMES = Object.keys(EMPTY) as (keyof Numbers)[];

/** Add days up. Averages come later, from the sums: an average of daily averages would be wrong. */
export function sumOf(days: Numbers[]): Numbers {
    return days.reduce<Numbers>((total, day) => Object.fromEntries(NAMES.map((name) => [name, total[name] + day[name]])) as unknown as Numbers, EMPTY);
}

/** One point per day, or one per week when the period is too long for single days. */
export function bucketsOf(days: AnalyticsDay[], longestDaily = LONGEST_DAILY): { weekly: boolean; buckets: Bucket[] } {
    if (days.length <= longestDaily) {
        return { weekly: false, buckets: days.map(({ date, ...numbers }) => ({ ...numbers, label: format(parseISO(date), "d MMM") })) };
    }
    const buckets: Bucket[] = [];
    for (let index = 0; index < days.length; index += 7) {
        const week = days.slice(index, index + 7);
        const start = parseISO(week[0]!.date);
        const end = addDays(start, week.length - 1);
        buckets.push({ ...sumOf(week), label: `${format(start, start.getMonth() === end.getMonth() ? "d" : "d MMM")}–${format(end, "d MMM")}` });
    }
    return { weekly: true, buckets };
}

/** The same number of days right before a period, to compare with. */
export function periodBefore({ start, end }: { start: string; end: string }) {
    const days = Math.round((Date.parse(end) - Date.parse(start)) / 86_400_000) + 1;
    return { start: format(addDays(parseISO(start), -days), "yyyy-MM-dd"), end: format(addDays(parseISO(start), -1), "yyyy-MM-dd") };
}
