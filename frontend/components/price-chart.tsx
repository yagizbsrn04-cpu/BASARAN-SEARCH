"use client";

import { useState, type KeyboardEvent, type PointerEvent } from "react";
import { formatPrice } from "@/lib/format";
import { dictionaries, type Locale } from "@/lib/i18n";
import { chartScale, nearest, type Range } from "@/lib/markets";
import type { Point, Price } from "@/lib/types";

const BOX = { width: 640, height: 220 };
const MARGIN = { left: 4, right: 76, top: 10, bottom: 30 };
const WIDTH = MARGIN.left + BOX.width + MARGIN.right;
const HEIGHT = MARGIN.top + BOX.height + MARGIN.bottom;

type Props = { points: Point[]; name: string; kind: Price["kind"]; range: Range; locale: Locale };

export function PriceChart({ points, name, kind, range, locale }: Props) {
  const t = dictionaries[locale];
  const [active, setActive] = useState<number | null>(null);
  if (points.length < 2) return <p className="py-10 text-faded">{t.chartEmpty}</p>;

  const { x, y, yTicks, times } = chartScale(points, BOX);
  const axis = new Intl.NumberFormat(locale, { maximumFractionDigits: 4 });
  const zone = { timeZone: "Europe/Istanbul" } as const;
  const full = new Intl.DateTimeFormat(locale, {
    ...zone,
    dateStyle: "medium",
    ...(range === "day" || range === "week" ? { timeStyle: "short" } : {}),
  });
  const short = new Intl.DateTimeFormat(locale, {
    ...zone,
    ...(range === "day" ? { timeStyle: "short" } : { day: "numeric", month: "short" }),
  });

  const line = points
    .map((point, index) => `${index ? "L" : "M"}${x(times[index]!).toFixed(1)} ${y(point.selling).toFixed(1)}`)
    .join("");
  const [start, end] = [times[0]!, times.at(-1)!];
  const timeTicks = [0, 1, 2, 3].map((step) => start + ((end - start) * step) / 3);
  const shown = active === null ? null : points[Math.min(active, points.length - 1)]!;

  function point(event: PointerEvent<SVGSVGElement>) {
    const frame = event.currentTarget.getBoundingClientRect();
    const inside = ((event.clientX - frame.left) / frame.width) * WIDTH - MARGIN.left;
    setActive(nearest(times, start + (inside / BOX.width) * (end - start)));
  }

  function move(event: KeyboardEvent) {
    const step = { ArrowLeft: -1, ArrowRight: 1 }[event.key];
    if (!step) return;
    event.preventDefault();
    const from = active ?? points.length - 1;
    setActive(Math.max(0, Math.min(points.length - 1, from + step)));
  }

  return (
    <figure className="relative">
      <svg
        viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
        className="w-full touch-pan-y"
        role="img"
        aria-label={t.chartOf(name)}
        tabIndex={0}
        onPointerMove={point}
        onPointerDown={point}
        onPointerLeave={() => setActive(null)}
        onKeyDown={move}
        onBlur={() => setActive(null)}
      >
        <g transform={`translate(${MARGIN.left} ${MARGIN.top})`} className="chart-text">
          {yTicks.map((tick) => (
            <g key={tick}>
              <line x2={BOX.width} y1={y(tick)} y2={y(tick)} stroke="var(--rule)" />
              <text x={BOX.width + 8} y={y(tick)} dy="0.35em">
                {axis.format(tick)}
              </text>
            </g>
          ))}
          {timeTicks.map((at, index) => (
            <text
              key={at}
              className={index === 1 || index === 2 ? "max-sm:hidden" : undefined}
              x={x(at)}
              y={BOX.height + 22}
              textAnchor={index === 0 ? "start" : index === 3 ? "end" : "middle"}
            >
              {short.format(at)}
            </text>
          ))}
          <path d={line} fill="none" stroke="var(--ink)" strokeWidth="2" strokeLinejoin="round" />
          {shown && (
            <>
              <line
                x1={x(Date.parse(shown.at))}
                x2={x(Date.parse(shown.at))}
                y2={BOX.height}
                stroke="var(--emulsion)"
              />
              <circle
                cx={x(Date.parse(shown.at))}
                cy={y(shown.selling)}
                r="5"
                fill="var(--ink)"
                stroke="var(--plate)"
                strokeWidth="2"
              />
            </>
          )}
        </g>
      </svg>
      <p aria-live="polite" className="min-h-6 text-faded">
        {shown && (
          <>
            <strong className="text-emulsion">{formatPrice(shown.selling, kind, locale)} TL</strong>{" "}
            {full.format(new Date(shown.at))}
          </>
        )}
      </p>
      <details className="mt-2">
        <summary className="cursor-pointer text-faded hover:text-emulsion">{t.asTable}</summary>
        <div className="mt-2 max-h-72 overflow-y-auto" tabIndex={0} role="region" aria-label={name}>
          <table className="w-full max-w-md">
            <thead>
              <tr className="text-left text-sm text-faded">
                <th scope="col" className="font-medium">
                  {t.time}
                </th>
                <th scope="col" className="text-right font-medium">
                  {t.selling}
                </th>
              </tr>
            </thead>
            <tbody>
              {points.toReversed().map((item) => (
                <tr key={item.at} className="border-t border-rule">
                  <td className="py-1">{full.format(new Date(item.at))}</td>
                  <td className="py-1 text-right">{formatPrice(item.selling, kind, locale)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </figure>
  );
}
