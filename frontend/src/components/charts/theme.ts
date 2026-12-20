import type { EChartsCoreOption } from "echarts/core";

import { useUi } from "@/stores/ui-store";

/**
 * The colours of all charts. They are checked as a set, in this order and against these backgrounds,
 * for people with colour blindness too. So do not change or reorder a single one.
 */
const THEMES = {
    light: {
        teal: "#00919a", orange: "#e2761b", blue: "#4474dd", magenta: "#c4579f", olive: "#7d9a1c",
        ink: "#14213a", soft: "#56637a", grid: "#e8edf3", axis: "#c3ccd8", surface: "#ffffff", border: "#dde3eb",
        ramp: ["#eef6f7", "#b5dcdf", "#6fbcc2", "#26939c", "#0a6f7a", "#07464f"],
    },
    dark: {
        teal: "#1fa3a3", orange: "#d9781f", blue: "#5b8def", magenta: "#cf62aa", olive: "#8aa62e",
        ink: "#e6ebf3", soft: "#97a5bc", grid: "#1f2d47", axis: "#33456a", surface: "#111c30", border: "#22314b",
        ramp: ["#16243c", "#17434f", "#1c6670", "#238c93", "#35b5b5", "#8fe3e0"],
    },
};

export type ChartTheme = (typeof THEMES)["light"];

export const useChartTheme = (): ChartTheme => useUi((state) => (state.dark ? THEMES.dark : THEMES.light));

interface TooltipRow {
    color?: string;
    name: string;
    value: string;
}

/** Built from elements, never from HTML text, because names of riders come from people. */
export function tooltipContent(title: string, rows: TooltipRow[]) {
    const box = document.createElement("div");
    box.className = "min-w-32 space-y-1 text-xs";
    const head = document.createElement("p");
    head.className = "text-muted-foreground";
    head.textContent = title;
    box.append(head);
    for (const { color, name, value } of rows) {
        const row = document.createElement("p");
        row.className = "flex items-center gap-2";
        if (color) {
            const key = document.createElement("span");
            key.className = "h-0.5 w-3 shrink-0 rounded-full";
            key.style.backgroundColor = color;
            row.append(key);
        }
        const number = document.createElement("b");
        number.className = "font-semibold tabular-nums text-foreground";
        number.textContent = value;
        const label = document.createElement("span");
        label.className = "text-muted-foreground";
        label.textContent = name;
        row.append(number, label);
        box.append(row);
    }
    return box;
}

/** What all charts have in common: quiet axes, one font, the tooltip, and no movement if it is unwanted. */
export function baseOption(theme: ChartTheme): EChartsCoreOption {
    return {
        animation: !window.matchMedia("(prefers-reduced-motion: reduce)").matches,
        animationDuration: 350,
        animationDurationUpdate: 250,
        textStyle: { fontFamily: "Inter Variable, system-ui, sans-serif", color: theme.soft, fontSize: 11 },
        grid: { left: 4, right: 12, top: 36, bottom: 4, containLabel: true },
        tooltip: tooltipStyle(theme),
        legend: legendStyle(theme),
    };
}

export const tooltipStyle = (theme: ChartTheme) => ({
    trigger: "axis", confine: true, backgroundColor: theme.surface, borderColor: theme.border, borderWidth: 1, padding: [8, 10],
    textStyle: { color: theme.ink, fontSize: 12 }, extraCssText: "border-radius: 7px; box-shadow: 0 4px 16px rgb(16 27 47 / 0.14);",
    axisPointer: { type: "line", lineStyle: { color: theme.axis, width: 1, type: "solid" } },
});

export const legendStyle = (theme: ChartTheme) => ({
    top: 0, left: 0, itemWidth: 14, itemHeight: 8, itemGap: 16, textStyle: { color: theme.soft, fontSize: 12 }, inactiveColor: theme.axis,
});

export const categoryAxis = (theme: ChartTheme, data: string[], extra: object = {}) => ({
    type: "category", data, axisTick: { show: false }, axisLine: { lineStyle: { color: theme.axis } },
    axisLabel: { color: theme.soft, hideOverlap: true, margin: 10 }, ...extra,
});

export const valueAxis = (theme: ChartTheme, extra: object = {}) => ({
    type: "value", minInterval: 1, splitNumber: 4, axisLine: { show: false }, axisTick: { show: false },
    splitLine: { lineStyle: { color: theme.grid, type: "solid" } }, axisLabel: { color: theme.soft }, ...extra,
});

export const lineSeries = (theme: ChartTheme, name: string, color: string, data: (number | null)[], extra: object = {}) => ({
    type: "line", name, data, color, symbol: "circle", symbolSize: 8, showSymbol: data.length < 3, connectNulls: true,
    lineStyle: { width: 2, cap: "round", join: "round" }, itemStyle: { borderColor: theme.surface, borderWidth: 2 },
    emphasis: { scale: false, lineStyle: { width: 2 } }, ...extra,
});

export const barSeries = (theme: ChartTheme, name: string, color: string, data: number[], extra: object = {}) => ({
    type: "bar", name, data, color, barMaxWidth: 22, barGap: "12%",
    // A thin line in the colour of the background separates neighbours better than a frame.
    itemStyle: { borderColor: theme.surface, borderWidth: 1, borderRadius: [4, 4, 0, 0] }, emphasis: { itemStyle: { opacity: 0.85 } }, ...extra,
});
