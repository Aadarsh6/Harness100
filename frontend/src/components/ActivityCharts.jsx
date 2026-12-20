import { useMemo } from "react";

import TimeSeries from "./TimeSeries";
import { K, SectionHeading } from "./ui";
import { fmtCompact, fmtDuration, fmtMs, fmtRate, titleCase } from "../lib/format";
import { providerColor } from "../lib/status";

/** Per-minute rate over a trailing window, so spiky polling reads as a trend. */
function rateAt(samples, i, pick, windowMs = 12000) {
  const current = samples[i];
  let j = i;
  while (j > 0 && current.t - samples[j - 1].t <= windowMs) j--;
  if (j === i) return null;
  const delta = pick(current) - pick(samples[j]);
  if (delta < 0) return null; // counter reset after a restart
  return (delta / ((current.t - samples[j].t) / 1000)) * 60;
}

function latest(rows, key) {
  for (let i = rows.length - 1; i >= 0; i--) {
    if (rows[i][key] != null) return rows[i][key];
  }
  return null;
}

function ChartCell({ title, note, series, rows, format, ...chart }) {
  return (
    <div className="min-w-0 border-b border-line py-6 lg:odd:pr-8 lg:even:border-l lg:even:pl-8">
      <K>{title}</K>
      <p className="mt-1 text-xs text-fg-3">{note}</p>

      <ul className="mt-4 flex flex-wrap gap-x-6 gap-y-2">
        {series.map((s) => {
          const value = latest(rows, s.key);
          return (
            <li key={s.key} className="flex items-baseline gap-2 text-[13px]">
              <span aria-hidden="true" className="size-2 translate-y-px rounded-full" style={{ background: s.color }} />
              <span className="text-fg-2">{s.label}</span>
              <span className="font-serif text-[26px] leading-none tabular-nums">
                {value === null ? "–" : format(value)}
              </span>
            </li>
          );
        })}
      </ul>

      <div className="mt-4">
        <TimeSeries rows={rows} series={series} format={format} {...chart} />
      </div>
    </div>
  );
}

export default function ActivityCharts({ samples }) {
  const names = useMemo(
    () => Object.keys(samples[samples.length - 1]?.gateways ?? {}).sort(),
    [samples]
  );

  const data = useMemo(() => {
    const calls = [], latency = [], tokens = [], load = [];

    samples.forEach((s, i) => {
      const callRow = { t: s.t };
      const latencyRow = { t: s.t };
      for (const name of names) {
        callRow[name] = rateAt(samples, i, (x) => x.gateways[name]?.attempts ?? 0);
        latencyRow[name] = s.gateways[name]?.latency ?? null;
      }
      calls.push(callRow);
      latency.push(latencyRow);

      tokens.push({
        t: s.t,
        input: rateAt(samples, i, (x) => Object.values(x.gateways).reduce((sum, g) => sum + g.tokensIn, 0)),
        output: rateAt(samples, i, (x) => Object.values(x.gateways).reduce((sum, g) => sum + g.tokensOut, 0)),
      });

      load.push({ t: s.t, pending: s.pending, active: s.active, waiting: s.waiting });
    });

    return { calls, latency, tokens, load };
  }, [samples, names]);

  const providerSeries = names.map((name) => ({
    key: name,
    label: titleCase(name),
    color: providerColor(name, names),
    area: names.length === 1,
  }));

  const span = samples.length > 1 ? fmtDuration(samples[samples.length - 1].t - samples[0].t) : null;

  return (
    <div>
      <SectionHeading
        title="Activity"
        description={
          span
            ? `Sampled in this browser every 2 seconds. ${span} collected so far; history resets when you reload.`
            : "Sampled in this browser every 2 seconds. History builds up while this page is open."
        }
      />

      <div className="grid border-t border-fg lg:grid-cols-2">
        <ChartCell
          title="Model calls per minute"
          note="Attempts sent to each provider, averaged over 12 seconds."
          series={providerSeries}
          rows={data.calls}
          format={fmtRate}
          emptyText="No model calls in this window"
        />
        <ChartCell
          title="Average latency"
          note="Mean time of successful calls since the runtime started."
          series={providerSeries}
          rows={data.latency}
          format={fmtMs}
          emptyText="No successful calls yet"
        />
        <ChartCell
          title="Work in flight"
          note="Pending jobs, and how busy the code sandbox is."
          series={[
            { key: "pending", label: "Pending", color: "var(--color-wait)", area: true },
            { key: "active", label: "Executing", color: "var(--color-run)" },
            { key: "waiting", label: "Waiting", color: "var(--color-fg-3)" },
          ]}
          rows={data.load}
          format={(v) => String(Math.round(v))}
          integer
          emptyText="Nothing in flight"
        />
        <ChartCell
          title="Tokens per minute"
          note="Reported by providers, all providers combined."
          series={[
            { key: "input", label: "Input", color: "var(--color-run)", area: true },
            { key: "output", label: "Output", color: "var(--color-acc)" },
          ]}
          rows={data.tokens}
          format={fmtCompact}
          emptyText="No tokens reported in this window"
        />
      </div>
    </div>
  );
}