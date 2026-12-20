import type { EChartsCoreOption } from "echarts/core";

import { barSeries, baseOption, categoryAxis, type ChartTheme, legendStyle, lineSeries, tooltipContent, tooltipStyle, valueAxis } from "@/components/charts/theme";
import type { ActivityCell, DeliveryStatus, RiderPerformance } from "@/types/api";
import { average, formatDuration, formatPercent, plural } from "@/utils/format";

import type { Bucket } from "./buckets";

interface AxisParam {
    dataIndex: number;
    seriesName: string;
    value: number | null;
    color: string;
    name: string;
}

const labels = (buckets: Bucket[]) => buckets.map((bucket) => bucket.label);
const minutes = (seconds: number | null) => (seconds === null ? null : Math.round(seconds / 6) / 10);

/** Every value at the pointer's day, also those of lines that the pointer does not touch. */
const numbersAt = (params: AxisParam[]) =>
    tooltipContent(params[0]?.name ?? "", params.map(({ seriesName, value, color }) => ({ color, name: seriesName, value: (value ?? 0).toLocaleString() })));

export function ordersOption(theme: ChartTheme, buckets: Bucket[]): EChartsCoreOption {
    return {
        ...baseOption(theme),
        tooltip: { ...tooltipStyle(theme), formatter: numbersAt },
        xAxis: categoryAxis(theme, labels(buckets), { boundaryGap: false }),
        yAxis: valueAxis(theme),
        series: [
            lineSeries(theme, "Placed", theme.blue, buckets.map((bucket) => bucket.orders)),
            lineSeries(theme, "Delivered", theme.teal, buckets.map((bucket) => bucket.completed)),
            lineSeries(theme, "Cancelled", theme.orange, buckets.map((bucket) => bucket.cancelled)),
        ],
    };
}

/** Thirteen states are too many for one ring. These five answer the question. */
export function statusGroups(statuses: Record<DeliveryStatus, number>) {
    const sum = (...names: DeliveryStatus[]) => names.reduce((total, name) => total + statuses[name], 0);
    return [
        { name: "Delivered", color: "teal", value: sum("DELIVERED") },
        { name: "Cancelled", color: "orange", value: sum("CANCELLED") },
        { name: "With a rider", color: "blue", value: sum("ASSIGNED", "EN_ROUTE_TO_PICKUP", "ARRIVED_AT_PICKUP", "PICKED_UP", "IN_TRANSIT", "ARRIVED_AT_DROPOFF") },
        { name: "Problem or return", color: "magenta", value: sum("DELIVERY_EXCEPTION", "RETURN_REQUIRED", "RETURNING", "RETURNED") },
        { name: "Waiting for a rider", color: "olive", value: sum("PLACED") },
    ] as const;
}

export function statusOption(theme: ChartTheme, groups: ReturnType<typeof statusGroups>): EChartsCoreOption {
    const total = groups.reduce((sum, group) => sum + group.value, 0);
    const present = groups.filter((group) => group.value > 0);
    return {
        ...baseOption(theme),
        title: {
            text: total.toLocaleString(), subtext: "orders", left: "center", top: "32%", itemGap: 2,
            textStyle: { color: theme.ink, fontSize: 24, fontWeight: 600 }, subtextStyle: { color: theme.soft, fontSize: 12 },
        },
        tooltip: {
            ...tooltipStyle(theme), trigger: "item",
            formatter: ({ name, value, color }: { name: string; value: number; color: string }) =>
                tooltipContent(name, [{ color, name: `of ${total.toLocaleString()} orders`, value: `${value.toLocaleString()} (${formatPercent(value, total)})` }]),
        },
        legend: {
            ...legendStyle(theme), top: "auto", bottom: 0, left: "center", itemGap: 12, icon: "circle", itemHeight: 9,
            formatter: (name: string) => `${name}  ${present.find((group) => group.name === name)?.value.toLocaleString() ?? ""}`,
        },
        series: [{
            type: "pie", radius: ["50%", "70%"], center: ["50%", "40%"], label: { show: false }, labelLine: { show: false },
            itemStyle: { borderColor: theme.surface, borderWidth: 2 }, emphasis: { scaleSize: 3 },
            data: present.map(({ name, color, value }) => ({ name, value, itemStyle: { color: theme[color] } })),
        }],
    };
}

export function successOption(theme: ChartTheme, buckets: Bucket[]): EChartsCoreOption {
    const share = ({ cohort_delivered, cohort_closed }: Bucket) => (cohort_closed === 0 ? null : Math.round((cohort_delivered / cohort_closed) * 1000) / 10);
    return {
        ...baseOption(theme), legend: { show: false }, grid: { left: 4, right: 12, top: 12, bottom: 4, containLabel: true },
        tooltip: {
            ...tooltipStyle(theme),
            formatter: ([param]: AxisParam[]) => {
                const bucket = buckets[param!.dataIndex]!;
                return tooltipContent(`Placed ${bucket.label}`, bucket.cohort_closed === 0 ? [{ name: "finished yet", value: "None" }] : [
                    { color: theme.teal, name: "delivered", value: formatPercent(bucket.cohort_delivered, bucket.cohort_closed) },
                    { name: `of ${plural(bucket.cohort_closed, "finished order")}`, value: String(bucket.cohort_delivered) },
                ]);
            },
        },
        xAxis: categoryAxis(theme, labels(buckets), { boundaryGap: false }),
        yAxis: valueAxis(theme, { min: 0, max: 100, interval: 25, axisLabel: { color: theme.soft, formatter: "{value}%" } }),
        series: [lineSeries(theme, "Success rate", theme.teal, buckets.map(share), { areaStyle: { opacity: 0.1 } })],
    };
}

/** Average minutes per day, with the average of the whole period as a dashed line. */
export function timeOption(theme: ChartTheme, buckets: Bucket[], kind: "delivery" | "dispatch", overall: number | null): EChartsCoreOption {
    const of = (bucket: Bucket) => average({ seconds: bucket[`${kind}_seconds`], count: bucket[`${kind}_count`] });
    const color = kind === "delivery" ? theme.teal : theme.blue;
    const reference = minutes(overall);
    return {
        ...baseOption(theme), legend: { show: false }, grid: { left: 4, right: 12, top: 20, bottom: 4, containLabel: true },
        tooltip: {
            ...tooltipStyle(theme),
            formatter: ([param]: AxisParam[]) => {
                const bucket = buckets[param!.dataIndex]!;
                const value = of(bucket);
                return tooltipContent(bucket.label, value === null ? [{ name: kind === "delivery" ? "delivered" : "accepted", value: "None" }] : [
                    { color, name: "on average", value: formatDuration(value) },
                    { name: kind === "delivery" ? "deliveries" : "accepted offers", value: String(bucket[`${kind}_count`]) },
                ]);
            },
        },
        xAxis: categoryAxis(theme, labels(buckets), { boundaryGap: false }),
        yAxis: valueAxis(theme, { min: 0, axisLabel: { color: theme.soft, formatter: "{value} min" } }),
        series: [lineSeries(theme, "Average", color, buckets.map((bucket) => minutes(of(bucket))), reference === null ? {} : {
            markLine: {
                silent: true, symbol: "none", lineStyle: { color: theme.soft, width: 1.5, type: [6, 4] }, data: [{ yAxis: reference }],
                label: {
                    position: "insideEndTop", color: theme.soft, fontSize: 11, backgroundColor: theme.surface, padding: [2, 4], borderRadius: 3,
                    formatter: `Average ${formatDuration(overall!)}`,
                },
            },
        })],
    };
}

export function jobsOption(theme: ChartTheme, buckets: Bucket[]): EChartsCoreOption {
    const stacked = { stack: "jobs" };
    return {
        ...baseOption(theme),
        tooltip: { ...tooltipStyle(theme), axisPointer: { type: "shadow", shadowStyle: { color: theme.grid, opacity: 0.5 } }, formatter: numbersAt },
        xAxis: categoryAxis(theme, labels(buckets)),
        yAxis: valueAxis(theme),
        series: [
            barSeries(theme, "Assigned", theme.teal, buckets.map((bucket) => bucket.jobs_assigned), { ...stacked, itemStyle: { borderColor: theme.surface, borderWidth: 1 } }),
            barSeries(theme, "Not assigned", theme.orange, buckets.map((bucket) => bucket.jobs - bucket.jobs_assigned), stacked),
        ],
    };
}

export function retriesOption(theme: ChartTheme, buckets: Bucket[]): EChartsCoreOption {
    // Escalations are rare next to repeated searches. A number on top makes the small bars readable.
    const numbered = { label: { show: buckets.length <= 7, position: "top", color: theme.ink, fontSize: 11 } };
    return {
        ...baseOption(theme),
        tooltip: { ...tooltipStyle(theme), axisPointer: { type: "shadow", shadowStyle: { color: theme.grid, opacity: 0.5 } }, formatter: numbersAt },
        xAxis: categoryAxis(theme, labels(buckets)),
        yAxis: valueAxis(theme),
        series: [
            barSeries(theme, "Repeated searches", theme.blue, buckets.map((bucket) => bucket.retries), numbered),
            barSeries(theme, "Escalated jobs", theme.magenta, buckets.map((bucket) => bucket.escalations), numbered),
        ],
    };
}

const horizontal = (theme: ChartTheme, riders: RiderPerformance[]) => ({
    ...baseOption(theme),
    grid: { left: 4, right: 36, top: 8, bottom: 4, containLabel: true },
    xAxis: valueAxis(theme),
    yAxis: categoryAxis(theme, riders.map((rider) => rider.name), {
        inverse: true, axisLine: { show: false }, axisLabel: { color: theme.ink, width: 130, overflow: "truncate", margin: 10 },
    }),
});

export function ridersOption(theme: ChartTheme, riders: RiderPerformance[]): EChartsCoreOption {
    return {
        ...horizontal(theme, riders), legend: { show: false },
        tooltip: {
            ...tooltipStyle(theme), trigger: "item",
            formatter: ({ dataIndex }: AxisParam) => {
                const rider = riders[dataIndex]!;
                const seconds = average({ seconds: rider.delivery_seconds, count: rider.completed });
                return tooltipContent(rider.name, [
                    { color: theme.teal, name: "delivered", value: String(rider.completed) },
                    { name: "on average", value: seconds === null ? "–" : formatDuration(seconds) },
                ]);
            },
        },
        series: [barSeries(theme, "Delivered", theme.teal, riders.map((rider) => rider.completed), {
            barMaxWidth: 16, itemStyle: { borderRadius: [0, 4, 4, 0] }, label: { show: true, position: "right", color: theme.ink, fontSize: 11 },
        })],
    };
}

export function answersOption(theme: ChartTheme, riders: RiderPerformance[]): EChartsCoreOption {
    const series = (name: string, color: string, value: (rider: RiderPerformance) => number, last = false) =>
        barSeries(theme, name, color, riders.map(value), {
            stack: "answers", barMaxWidth: 16, itemStyle: { borderColor: theme.surface, borderWidth: 1, borderRadius: last ? [0, 4, 4, 0] : 0 },
        });
    return {
        ...horizontal(theme, riders), grid: { left: 4, right: 12, top: 34, bottom: 4, containLabel: true },
        tooltip: { ...tooltipStyle(theme), axisPointer: { type: "shadow", shadowStyle: { color: theme.grid, opacity: 0.5 } }, formatter: numbersAt },
        series: [
            series("Accepted", theme.teal, (rider) => rider.offers.accepted),
            series("Rejected", theme.orange, (rider) => rider.offers.rejected),
            series("Expired", theme.blue, (rider) => rider.offers.expired, true),
        ],
    };
}

export const WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
const hourLabel = (hour: number) => `${String(hour).padStart(2, "0")}:00`;

export function activityOption(theme: ChartTheme, cells: ActivityCell[]): EChartsCoreOption {
    const most = Math.max(1, ...cells.map((cell) => cell.orders));
    const counts = new Map(cells.map((cell) => [`${cell.weekday}-${cell.hour}`, cell.orders]));
    const data = WEEKDAYS.flatMap((_, day) => Array.from({ length: 24 }, (_hour, hour) => [hour, day, counts.get(`${day + 1}-${hour}`) ?? 0]));
    return {
        ...baseOption(theme), legend: { show: false }, grid: { left: 4, right: 4, top: 8, bottom: 40, containLabel: true },
        tooltip: {
            ...tooltipStyle(theme), trigger: "item",
            formatter: ({ value: [hour, day, orders] }: { value: [number, number, number] }) =>
                tooltipContent(`${WEEKDAYS[day]!}, ${hourLabel(hour)}–${hourLabel((hour + 1) % 24)}`, [{ name: orders === 1 ? "order" : "orders", value: String(orders) }]),
        },
        xAxis: categoryAxis(theme, Array.from({ length: 24 }, (_, hour) => String(hour).padStart(2, "0")), { axisLine: { show: false }, splitArea: { show: false } }),
        yAxis: categoryAxis(theme, WEEKDAYS.map((day) => day.slice(0, 3)), { inverse: true, axisLine: { show: false } }),
        visualMap: {
            type: "continuous", min: 0, max: most, orient: "horizontal", left: "center", bottom: 0, itemWidth: 10, itemHeight: 140, calculable: false,
            text: [`${most} orders an hour`, "0"], textStyle: { color: theme.soft, fontSize: 11 }, inRange: { color: theme.ramp },
        },
        series: [{ type: "heatmap", data, itemStyle: { borderColor: theme.surface, borderWidth: 2, borderRadius: 3 }, emphasis: { itemStyle: { borderColor: theme.ink, borderWidth: 1 } } }],
    };
}

export function completedOption(theme: ChartTheme, days: { label: string; completed: number }[]): EChartsCoreOption {
    return {
        ...baseOption(theme), legend: { show: false }, grid: { left: 4, right: 8, top: 12, bottom: 4, containLabel: true },
        tooltip: { ...tooltipStyle(theme), axisPointer: { type: "shadow", shadowStyle: { color: theme.grid, opacity: 0.5 } }, formatter: numbersAt },
        xAxis: categoryAxis(theme, days.map((day) => day.label)),
        yAxis: valueAxis(theme),
        series: [barSeries(theme, "Delivered", theme.teal, days.map((day) => day.completed))],
    };
}
