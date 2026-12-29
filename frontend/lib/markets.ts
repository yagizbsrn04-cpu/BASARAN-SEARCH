import type { Point } from "./types";

export const RANGES = ["day", "week", "month", "quarter"] as const;
export type Range = (typeof RANGES)[number];

export const parseRange = (value: unknown): Range =>
  RANGES.find((range) => range === value) ?? "month";

/** Round values that divide the axis into about `count` steps and enclose all prices. */
export function ticks(low: number, high: number, count = 4): number[] {
  const span = high - low || Math.abs(high) * 0.01 || 1;
  const power = 10 ** Math.floor(Math.log10(span / count));
  const step = [1, 2, 5, 10].map((n) => n * power).find((size) => span / size <= count)!;
  const first = Math.floor(low / step);
  const last = Math.ceil(high / step);
  return Array.from({ length: last - first + 1 }, (_, index) =>
    Number(((first + index) * step).toPrecision(12)),
  );
}

export type Scale = {
  x: (at: number) => number;
  y: (price: number) => number;
  yTicks: number[];
  times: number[];
};

export function chartScale(points: Point[], box: { width: number; height: number }): Scale {
  const times = points.map((point) => Date.parse(point.at));
  const prices = points.map((point) => point.selling);
  const yTicks = ticks(Math.min(...prices), Math.max(...prices));
  const [bottom, top] = [yTicks[0]!, yTicks.at(-1)!];
  const [start, end] = [times[0]!, times.at(-1)!];
  return {
    times,
    yTicks,
    x: (at) => ((at - start) / (end - start || 1)) * box.width,
    y: (price) => box.height - ((price - bottom) / (top - bottom || 1)) * box.height,
  };
}

/** The index of the point closest in time. `times` is in ascending order. */
export function nearest(times: number[], at: number): number {
  let best = 0;
  times.forEach((time, index) => {
    if (Math.abs(time - at) < Math.abs(times[best]! - at)) best = index;
  });
  return best;
}
