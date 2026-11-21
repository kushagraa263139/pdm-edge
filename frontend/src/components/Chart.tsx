import * as echarts from "echarts/core";
import { BarChart, HeatmapChart, LineChart, ScatterChart } from "echarts/charts";
import {
  DataZoomComponent, GridComponent, LegendComponent, MarkAreaComponent, MarkLineComponent, TooltipComponent, VisualMapComponent,
} from "echarts/components";
import { CanvasRenderer } from "echarts/renderers";
import { useEffect, useRef } from "react";

echarts.use([LineChart, BarChart, ScatterChart, HeatmapChart, GridComponent, TooltipComponent, LegendComponent,
  MarkLineComponent, MarkAreaComponent, DataZoomComponent, VisualMapComponent, CanvasRenderer]);

export const C = {
  grid: "#1e2934", axis: "#3a4a59", label: "#7d8b99", text: "#e6edf3",
  brand: "#2dd4bf", info: "#38bdf8", warn: "#f59e0b", high: "#f97316", crit: "#ef4444", ok: "#22c55e", violet: "#a78bfa", muted: "#5d6c7a",
};

/** Shared dark-industrial defaults merged into every chart. */
export const base = (o: echarts.EChartsCoreOption): echarts.EChartsCoreOption => ({
  backgroundColor: "transparent",
  animationDuration: 500,
  textStyle: { fontFamily: "'Inter Variable', Inter, sans-serif", color: C.label },
  grid: { left: 52, right: 18, top: 28, bottom: 34, containLabel: false },
  tooltip: {
    trigger: "axis", backgroundColor: "rgba(11,15,20,0.96)", borderColor: "#2a3744", borderWidth: 1,
    textStyle: { color: C.text, fontSize: 12 }, axisPointer: { lineStyle: { color: "#3a4a59" }, crossStyle: { color: "#3a4a59" } },
  },
  legend: { top: 0, left: "center", textStyle: { color: C.label, fontSize: 11 }, itemWidth: 14, itemHeight: 3, icon: "rect" },
  ...o,
});

export const axis = (extra: Record<string, unknown> = {}) => ({
  axisLine: { lineStyle: { color: C.axis } }, axisTick: { show: false },
  axisLabel: { color: C.label, fontSize: 11 }, splitLine: { lineStyle: { color: C.grid } },
  nameTextStyle: { color: C.label, fontSize: 11 }, ...extra,
});

export function Chart({ option, height = 260, className }: { option: echarts.EChartsCoreOption; height?: number; className?: string }) {
  const el = useRef<HTMLDivElement>(null);
  const chart = useRef<echarts.ECharts | null>(null);

  useEffect(() => {
    if (!el.current) return;
    chart.current = echarts.init(el.current, undefined, { renderer: "canvas" });
    const ro = new ResizeObserver(() => chart.current?.resize());
    ro.observe(el.current);
    return () => {
      ro.disconnect();
      chart.current?.dispose();
    };
  }, []);

  useEffect(() => {
    chart.current?.setOption(option, { notMerge: true, lazyUpdate: true });
  }, [option]);

  return <div ref={el} className={className} style={{ height, width: "100%" }} />;
}
