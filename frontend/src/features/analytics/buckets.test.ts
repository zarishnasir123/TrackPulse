import type { AnalyticsDay } from "@/types/api";
import { average } from "@/utils/format";

import { bucketsOf, periodBefore, sumOf } from "./buckets";

function day(date: string, numbers: Partial<AnalyticsDay> = {}): AnalyticsDay {
    return {
        date, orders: 0, completed: 0, cancelled: 0, assignments: 0, delivery_seconds: 0, delivery_count: 0, dispatch_seconds: 0,
        dispatch_count: 0, cohort_orders: 0, cohort_delivered: 0, cohort_closed: 0, jobs: 0, jobs_assigned: 0, retries: 0, escalations: 0, ...numbers,
    };
}

test("an average comes from all deliveries, not from the averages of the days", () => {
    const total = sumOf([
        day("2026-12-01", { delivery_seconds: 600, delivery_count: 1 }), day("2026-12-02", { delivery_seconds: 9000, delivery_count: 9 }),
    ]);
    // The average of the daily averages would be 800.
    expect(average({ seconds: total.delivery_seconds, count: total.delivery_count })).toBe(960);
});

test("long periods are shown in weeks that keep every number", () => {
    const days = Array.from({ length: 90 }, (_, index) => day(new Date(Date.UTC(2026, 8, 1 + index)).toISOString().slice(0, 10), { orders: index }));
    const { weekly, buckets } = bucketsOf(days);
    expect(weekly).toBe(true);
    expect(buckets).toHaveLength(13);
    expect(buckets[0]!.label).toBe("1–7 Sep");
    expect(buckets[4]!.label).toBe("29 Sep–5 Oct");
    expect(sumOf(buckets).orders).toBe(sumOf(days).orders);
    expect(bucketsOf(days.slice(0, 30)).weekly).toBe(false);
});

test("the period before has the same length and ends right before", () => {
    expect(periodBefore({ start: "2026-12-01", end: "2026-12-30" })).toEqual({ start: "2026-11-01", end: "2026-11-30" });
    expect(periodBefore({ start: "2026-03-01", end: "2026-03-01" })).toEqual({ start: "2026-02-28", end: "2026-02-28" });
});
