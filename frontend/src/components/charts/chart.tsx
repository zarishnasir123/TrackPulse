import { BarChart, HeatmapChart, LineChart, PieChart } from "echarts/charts";
import { GridComponent, LegendComponent, MarkLineComponent, TitleComponent, TooltipComponent, VisualMapComponent } from "echarts/components";
import { type ECharts, type EChartsCoreOption, init, use as register } from "echarts/core";
import { SVGRenderer } from "echarts/renderers";
import { useEffect, useRef } from "react";

import { cn } from "@/lib/utils";

// Only these parts of ECharts end up in the download.
register([
    BarChart, HeatmapChart, LineChart, PieChart, GridComponent, LegendComponent, MarkLineComponent, TitleComponent, TooltipComponent,
    VisualMapComponent, SVGRenderer,
]);

/** The thin layer between React and ECharts. Load it lazily: ChartPanel does. */
export default function Chart({ option, label, className }: { option: EChartsCoreOption; label: string; className?: string }) {
    const box = useRef<HTMLDivElement>(null);
    const chart = useRef<ECharts | null>(null);

    useEffect(() => {
        const instance = init(box.current!, null, { renderer: "svg" });
        chart.current = instance;
        const watch = new ResizeObserver(() => instance.resize());
        watch.observe(box.current!);
        return () => {
            watch.disconnect();
            instance.dispose();
            chart.current = null;
        };
    }, []);

    useEffect(() => {
        chart.current?.setOption(option, { notMerge: true });
    }, [option]);

    return <div ref={box} role="img" aria-label={label} className={cn("w-full", className)} />;
}
