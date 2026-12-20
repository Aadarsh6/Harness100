import { Dot, Meter, SegmentMeter } from "./ui";
import { cn, fmtInt, fmtMs, titleCase } from "../lib/format";
import { providerColor } from "../lib/status";

/** Model calls made in the last few seconds, from the browser's own samples. */
function recentCalls(samples, windowMs = 10000) {
  if (samples.length < 2) return 0;
  const last = samples[samples.length - 1];
  let base = samples[0];
  for (let i = samples.length - 1; i >= 0; i--) {
    base = samples[i];
    if (last.t - samples[i].t >= windowMs) break;
  }
  const total = (s) =>
    Object.values(s.gateways).reduce((sum, g) => sum + g.attempts, 0);
  return Math.max(0, total(last) - total(base));
}

function Node({ title, source, flowing, children }) {
  return (
    <div className="relative min-w-0 bg-canvas px-5 py-6 first:pl-0">
      {flowing && (
        <span aria-hidden="true" className="flow-x absolute inset-x-0 top-0" />
      )}
      <div className="flex items-baseline justify-between gap-3">
        <h3 className="text-[11px] font-medium uppercase tracking-[0.09em] text-fg-3">{title}</h3>
        <span className="hidden text-xs text-fg-3 xl:inline">{source}</span>
      </div>
      {children}
    </div>
  );
}

function Big({ value, unit }) {
  return (
    <p className="mt-4 flex items-baseline gap-2">
      <span className="font-serif text-[46px] leading-none tracking-[-0.02em] tabular-nums">
        {value}
      </span>
      <span className="text-[13px] text-fg-3">{unit}</span>
    </p>
  );
}

export default function Pipeline({ metrics, samples }) {
  const { workers, queue, sandbox, providers, reconcilerRunning } = metrics;
  const names = providers.map((p) => p.name);
  const totalCalls = providers.reduce((s, p) => s + p.attempts, 0);

  return (
    <div className="grid gap-px border-y border-line border-t-fg bg-line sm:grid-cols-2 lg:grid-cols-4">
      <Node title="01 · Job queue" source="Redis" flowing={queue.pending > 0}>
        <Big
          value={fmtInt(queue.pending)}
          unit={queue.pending === 1 ? "job pending" : "jobs pending"}
        />
        <p className="mt-4 text-[13px] leading-relaxed text-fg-2">
          Delivered to workers, not yet acknowledged. The stream holds{" "}
          {fmtInt(queue.stream)} {queue.stream === 1 ? "entry" : "entries"}.
        </p>
      </Node>

      <Node title="02 · Workers" source="Services" flowing={workers.running > 0 && queue.pending > 0}>
        <Big value={workers.running} unit={`of ${workers.configured} running`} />
        <div className="mt-4">
          <SegmentMeter
            value={workers.running}
            max={workers.configured}
            tone="ok"
            label="workers running"
          />
        </div>
        <p className="mt-4 flex items-center gap-2 text-[13px] text-fg-2">
          <Dot tone={reconcilerRunning ? "ok" : "bad"} />
          Reconciler {reconcilerRunning ? "running" : "stopped"}
        </p>
      </Node>

      <Node title="03 · Model providers" source="LLM gateway" flowing={recentCalls(samples) > 0}>
        <Big value={fmtInt(totalCalls)} unit="calls so far" />
        <ul className="mt-4 space-y-3">
          {providers.map((p) => (
            <li key={p.name}>
              <div className="flex items-center justify-between gap-3 text-[13px]">
                <span className="flex items-center gap-2">
                  <span
                    aria-hidden="true"
                    className="size-2 rounded-full"
                    style={{ background: providerColor(p.name, names) }}
                  />
                  {titleCase(p.name)}
                </span>
                <span className="tabular-nums text-fg-2">
                  {p.latency !== null ? fmtMs(p.latency) : "no latency yet"}
                </span>
              </div>
              <Meter value={p.successful} max={p.attempts} tone="ok" className="mt-1.5" />
            </li>
          ))}
        </ul>
      </Node>

      <Node title="04 · Code sandbox" source="Docker" flowing={sandbox.active > 0}>
        <Big value={sandbox.active} unit={`of ${sandbox.maxConcurrency} slots busy`} />
        <div className="mt-4">
          <SegmentMeter
            value={sandbox.active}
            max={sandbox.maxConcurrency}
            tone="run"
            label="sandbox slots in use"
          />
        </div>
        <p className={cn("mt-4 text-[13px]", sandbox.waiting ? "text-wait" : "text-fg-2")}>
          {sandbox.waiting} of {sandbox.maxQueue} queue places taken.{" "}
          {fmtInt(sandbox.completed)} runs completed.
        </p>
      </Node>
    </div>
  );
}