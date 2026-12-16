import { useEffect, useId, useMemo, useRef, useState } from "react";

import { fmtDuration } from "../lib/format";

const M = { top: 10, right: 10, bottom: 24, left: 44 };

function niceMax(value, integer) {
  if (!(value > 0)) return integer ? 2 : 1;

  const p = 10 ** Math.floor(Math.log10(value));
  const n = value / p;

  let step;
  if (n <= 1) step = 1;
  else if (n <= 2) step = 2;
  else if (integer) step = p >= 10 && n <= 5 ? 5 : n <= 4 ? 4 : 10;
  else step = n <= 5 ? 5 : 10;

  const max = step * p;
  return integer ? Math.max(2, max) : max;
}

/**
 * Small hand-drawn SVG time series. `rows` are { t, [seriesKey]: number | null }.
 * A null value breaks the line instead of drawing a false zero.
 */
export default function TimeSeries({
  rows,
  series,
  height = 176,
  integer = false,
  format = String,
  emptyText = "No activity in this window",
}) {
  const wrap = useRef(null);
  const uid = useId().replace(/:/g, "");
  const [width, setWidth] = useState(0);
  const [hover, setHover] = useState(null);

  useEffect(() => {
    const el = wrap.current;
    if (!el) return;

    const observer = new ResizeObserver(([entry]) =>
      setWidth(Math.floor(entry.contentRect.width))
    );
    observer.observe(el);
    return () => observer.disconnect();
  }, []);

  const g = useMemo(() => {
    if (rows.length < 2 || width < 80) return null;

    const t0 = rows[0].t;
    const t1 = rows[rows.length - 1].t;
    const iw = width - M.left - M.right;
    const ih = height - M.top - M.bottom;

    let max = 0;
    for (const row of rows) {
      for (const s of series) {
        const v = row[s.key];
        if (v != null && v > max) max = v;
      }
    }

    const yMax = niceMax(max, integer);
    const x = (t) => M.left + ((t - t0) / (t1 - t0 || 1)) * iw;
    const y = (v) => M.top + ih - (v / yMax) * ih;
    const base = y(0).toFixed(1);

    const lines = series.map((s) => {
      const segments = [];
      let current = [];

      for (const row of rows) {
        const v = row[s.key];
        if (v == null) {
          if (current.length) segments.push(current);
          current = [];
        } else {
          current.push([x(row.t), y(v)]);
        }
      }
      if (current.length) segments.push(current);

      const point = ([px, py]) => `${px.toFixed(1)},${py.toFixed(1)}`;

      const d = segments
        .map((seg) => seg.map((p, i) => `${i ? "L" : "M"}${point(p)}`).join(""))
        .join("");

      const area = s.area
        ? segments
            .filter((seg) => seg.length > 1)
            .map(
              (seg) =>
                `M${seg[0][0].toFixed(1)},${base}` +
                seg.map((p) => `L${point(p)}`).join("") +
                `L${seg[seg.length - 1][0].toFixed(1)},${base}Z`
            )
            .join("")
        : null;

      return { d, area, color: s.color };
    });

    return { t0, t1, iw, yMax, max, x, y, lines };
  }, [rows, series, width, height, integer]);

  function onMove(event) {
    if (!g) return;

    const rect = event.currentTarget.getBoundingClientRect();
    const px = event.clientX - rect.left;
    const t = g.t0 + ((px - M.left) / g.iw) * (g.t1 - g.t0);

    let best = 0;
    let bestDistance = Infinity;
    rows.forEach((row, i) => {
      const distance = Math.abs(row.t - t);
      if (distance < bestDistance) {
        bestDistance = distance;
        best = i;
      }
    });

    setHover(best);
  }

  const hoverRow = g && hover !== null ? rows[hover] : null;
  const hoverX = hoverRow ? g.x(hoverRow.t) : 0;
  const flip = hoverX > width * 0.6;

  return (
    <div ref={wrap} className="relative w-full" style={{ height }}>
      {!g && (
        <p className="grid h-full place-items-center text-[13px] text-fg-3">
          Collecting samples…
        </p>
      )}

      {g && (
        <>
          <svg
            width={width}
            height={height}
            role="img"
            aria-label={series.map((s) => s.label).join(", ")}
            onPointerMove={onMove}
            onPointerLeave={() => setHover(null)}
            style={{ display: "block", touchAction: "pan-y" }}
          >
            <defs>
              {g.lines.map((line, i) => (
                <linearGradient
                  key={i}
                  id={`area-${uid}-${i}`}
                  x1="0"
                  y1="0"
                  x2="0"
                  y2="1"
                >
                  <stop offset="0%" stopColor={line.color} stopOpacity="0.22" />
                  <stop offset="100%" stopColor={line.color} stopOpacity="0" />
                </linearGradient>
              ))}
            </defs>

            {[0, g.yMax / 2, g.yMax].map((v) => (
              <g key={v}>
                <line
                  x1={M.left}
                  x2={width - M.right}
                  y1={g.y(v)}
                  y2={g.y(v)}
                  stroke="var(--color-line)"
                  strokeWidth="1"
                />
                <text
                  x={M.left - 8}
                  y={g.y(v)}
                  dy="4"
                  textAnchor="end"
                  fontSize="11"
                  fill="var(--color-fg-3)"
                >
                  {format(v)}
                </text>
              </g>
            ))}

            <text
              x={M.left}
              y={height - 6}
              fontSize="11"
              fill="var(--color-fg-3)"
            >
              {fmtDuration(g.t1 - g.t0)} ago
            </text>
            <text
              x={width - M.right}
              y={height - 6}
              fontSize="11"
              textAnchor="end"
              fill="var(--color-fg-3)"
            >
              now
            </text>

            {g.lines.map(
              (line, i) =>
                line.area && (
                  <path key={`a${i}`} d={line.area} fill={`url(#area-${uid}-${i})`} />
                )
            )}

            {g.lines.map((line, i) => (
              <path
                key={`l${i}`}
                d={line.d}
                fill="none"
                stroke={line.color}
                strokeWidth="1.75"
                strokeLinejoin="round"
                strokeLinecap="round"
              />
            ))}

            {hoverRow && (
              <g pointerEvents="none">
                <line
                  x1={hoverX}
                  x2={hoverX}
                  y1={M.top}
                  y2={height - M.bottom}
                  stroke="var(--color-line-strong)"
                />
                {series.map(
                  (s) =>
                    hoverRow[s.key] != null && (
                      <circle
                        key={s.key}
                        cx={hoverX}
                        cy={g.y(hoverRow[s.key])}
                        r="3.5"
                        fill={s.color}
                        stroke="var(--color-panel)"
                        strokeWidth="2"
                      />
                    )
                )}
              </g>
            )}
          </svg>

          {g.max === 0 && (
            <p className="pointer-events-none absolute inset-x-0 top-[40%] text-center text-[13px] text-fg-3">
              {emptyText}
            </p>
          )}

          {hoverRow && (
            <div
              className="pointer-events-none absolute top-2 z-10 min-w-36 rounded-lg border border-line-strong bg-raised px-3 py-2 text-xs shadow-lg shadow-black/30"
              style={
                flip
                  ? { right: width - hoverX + 12 }
                  : { left: hoverX + 12 }
              }
            >
              <p className="mb-1.5 text-fg-3">
                {new Date(hoverRow.t).toLocaleTimeString()}
              </p>
              {series.map((s) => (
                <p key={s.key} className="flex items-center justify-between gap-4">
                  <span className="flex items-center gap-2 text-fg-2">
                    <span
                      className="size-2 rounded-full"
                      style={{ background: s.color }}
                    />
                    {s.label}
                  </span>
                  <span className="tabular-nums">
                    {hoverRow[s.key] != null ? format(hoverRow[s.key]) : "–"}
                  </span>
                </p>
              ))}
            </div>
          )}
        </>
      )}
    </div>
  );
}
