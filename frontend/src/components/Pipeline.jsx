import { Dot, Meter, Panel, SegmentMeter } from "./ui";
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

function Stage({ title, source, children }) {
  return (
    <div className="min-w-0">
      <div className="flex items-baseline justify-between gap-3">
        <h3 className="text-[13px] font-medium leading-5 text-fg-2">{title}</h3>
        <span className="text-xs text-fg-3">{source}</span>
      </div>
      <div className="mt-3">{children}</div>
    </div>
  );
}

function Big({ value, unit }) {
  return (
    <p className="flex items-baseline gap-2">
      <span className="text-[40px] font-light leading-none tracking-[-0.02em] tabular-nums">
        {value}
      </span>
      <span className="text-[13px] text-fg-3">{unit}</span>
    </p>
  );
}

function WorkerGrid({ running, total }) {
  const columns = Math.min(total, 10);
  const cell = total <= 6 ? 20 : 12;

  return (
    <div
      className="mt-4 grid gap-1"
      style={{ gridTemplateColumns: `repeat(${columns}, ${cell}px)` }}
      role="img"
      aria-label={`${running} of ${total} workers running`}
    >
      {Array.from({ length: Math.min(total, 200) }, (_, i) => (
        <span
          key={i}
          style={{ width: cell, height: cell }}
          className={cn(
            "rounded-[3px] transition-colors duration-300",
            i < running ? "bg-ok" : "bg-raised"
          )}
        />
      ))}
    </div>
  );
}

function Rail({ flowing, top, left = 0, right = 0 }) {
  return (
    <span
      aria-hidden="true"
      className={cn("absolute", flowing ? "flow-x" : "rail-x")}
      style={{ top, left, right }}
    />
  );
}

export default function Pipeline({ metrics, samples }) {
  const { workers, queue, sandbox, providers, reconcilerRunning } = metrics;
  const names = providers.map((p) => p.name);

  const flow = {
    queue: queue.pending > 0,
    providers: recentCalls(samples) > 0,
    sandbox: sandbox.active > 0,
  };

  const stageBorder = "border-line max-lg:border-t max-lg:pt-6";

  return (
    <Panel className="p-6">
      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_36px_minmax(0,1fr)_52px_minmax(0,1.7fr)] lg:gap-x-3 lg:gap-y-0">
        {/* Queue */}
        <div className="lg:col-start-1 lg:row-span-2 lg:row-start-1">
          <Stage title="Job queue" source="Redis">
            <Big
              value={fmtInt(queue.pending)}
              unit={queue.pending === 1 ? "job pending" : "jobs pending"}
            />
            <p className="mt-4 max-w-[30ch] text-[13px] leading-relaxed text-fg-2">
              Delivered to workers and not yet acknowledged. The stream holds{" "}
              {fmtInt(queue.stream)} {queue.stream === 1 ? "entry" : "entries"}.
            </p>
          </Stage>
        </div>

        <div className="relative hidden lg:col-start-2 lg:row-start-1 lg:block">
          <Rail flowing={flow.queue} top={52} />
        </div>

        {/* Workers */}
        <div className={cn("lg:col-start-3 lg:row-span-2 lg:row-start-1", stageBorder)}>
          <Stage title="Workers" source="Services">
            <Big
              value={workers.running}
              unit={`of ${workers.configured} running`}
            />
            <WorkerGrid running={workers.running} total={workers.configured} />
            <p className="mt-4 flex items-center gap-2 text-[13px] text-fg-2">
              <Dot tone={reconcilerRunning ? "ok" : "bad"} />
              Reconciler {reconcilerRunning ? "running" : "stopped"}
            </p>
          </Stage>
        </div>

        {/* Fork from workers to providers and sandbox */}
        <div className="relative hidden lg:col-start-4 lg:row-start-1 lg:block">
          <Rail flowing={flow.providers || flow.sandbox} top={52} right="50%" />
          <span
            aria-hidden="true"
            className="absolute w-px bg-line-strong"
            style={{ left: "50%", top: 10, bottom: 0 }}
          />
          <Rail flowing={flow.providers} top={10} left="50%" />
        </div>

        <div className="relative hidden lg:col-start-4 lg:row-start-2 lg:block">
          <span
            aria-hidden="true"
            className="absolute w-px bg-line-strong"
            style={{ left: "50%", top: 0, height: 34 }}
          />
          <Rail flowing={flow.sandbox} top={34} left="50%" />
        </div>

        {/* Providers */}
        <div
          className={cn(
            "lg:col-start-5 lg:row-start-1 lg:border-b lg:pb-6",
            stageBorder
          )}
        >
          <Stage title="Model providers" source="LLM gateway">
            {providers.length === 0 ? (
              <p className="text-[13px] text-fg-2">No providers are configured.</p>
            ) : (
              <ul className="space-y-4">
                {providers.map((p) => {
                  const rate = p.attempts > 0 ? p.successful / p.attempts : null;
                  return (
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
                          {p.latency !== null ? fmtMs(p.latency) : "No latency yet"}
                        </span>
                      </div>
                      <Meter
                        value={p.successful}
                        max={p.attempts}
                        tone="ok"
                        className="mt-2"
                      />
                      <p className="mt-1.5 text-xs text-fg-3">
                        {fmtInt(p.attempts)} {p.attempts === 1 ? "call" : "calls"}
                        {rate !== null && `, ${Math.round(rate * 100)}% succeeded`}
                      </p>
                    </li>
                  );
                })}
              </ul>
            )}
          </Stage>
        </div>

        {/* Sandbox */}
        <div className={cn("lg:col-start-5 lg:row-start-2 lg:pt-6", stageBorder)}>
          <Stage title="Code sandbox" source="Docker">
            <div className="space-y-4">
              <div>
                <div className="mb-2 flex justify-between text-[13px]">
                  <span className="text-fg-2">Executing</span>
                  <span className="tabular-nums">
                    {sandbox.active} of {sandbox.maxConcurrency}
                  </span>
                </div>
                <SegmentMeter
                  value={sandbox.active}
                  max={sandbox.maxConcurrency}
                  tone="run"
                  label="sandbox slots in use"
                />
              </div>

              <div>
                <div className="mb-2 flex justify-between text-[13px]">
                  <span className="text-fg-2">Waiting for a slot</span>
                  <span className="tabular-nums">
                    {sandbox.waiting} of {sandbox.maxQueue}
                  </span>
                </div>
                <SegmentMeter
                  value={sandbox.waiting}
                  max={sandbox.maxQueue}
                  tone="wait"
                  label="sandbox queue places taken"
                />
              </div>

              <dl className="flex flex-wrap gap-x-8 gap-y-2 pt-1 text-[13px]">
                {[
                  ["Completed", sandbox.completed],
                  ["Peak slots used", sandbox.peak],
                  ["Cancelled", sandbox.cancelled],
                ].map(([label, value]) => (
                  <div key={label} className="flex items-baseline gap-2">
                    <dd className="tabular-nums">{fmtInt(value)}</dd>
                    <dt className="text-fg-3">{label}</dt>
                  </div>
                ))}
              </dl>
            </div>
          </Stage>
        </div>
      </div>
    </Panel>
  );
}
