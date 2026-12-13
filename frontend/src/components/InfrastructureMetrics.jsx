
import {
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  Legend,
  ResponsiveContainer,
} from "recharts";


const tooltipStyle = {
  backgroundColor: "#18181b",
  border: "1px solid #3f3f46",
  borderRadius: "8px",
  color: "#fafafa",
};


function ChartCard({ title, children }) {
  return (
    <div className="min-w-0 rounded-xl border border-zinc-800 bg-zinc-900/40 p-5">

      <h3 className="mb-5 text-sm font-medium">
        {title}
      </h3>

      <div className="h-64 w-full">
        <ResponsiveContainer width="100%" height="100%">
          {children}
        </ResponsiveContainer>
      </div>

    </div>
  );
}


function ResourceBar({ label, used, total }) {

  const percent = total > 0
    ? Math.min(100, (used / total) * 100)
    : 0;

  return (
    <div>

      <div className="mb-2 flex justify-between text-sm">

        <span className="text-zinc-400">
          {label}
        </span>

        <span className="tabular-nums">
          {used}/{total}
        </span>

      </div>

      <div className="h-2 overflow-hidden rounded-full bg-zinc-800">

        <div
          className="h-full rounded-full bg-lime-400 transition-all"
          style={{ width: `${percent}%` }}
        />

      </div>

    </div>
  );
}


export default function InfrastructureMetrics({
  metrics,
}) {

  if (!metrics) return null;

  const providers = Object.entries(
    metrics.gateways ?? {}
  ).map(([name, gateway]) => ({
    name,
    attempts: gateway.total_attempts,
    successful: gateway.successful_attempts,
    failed: gateway.failed_attempts,
    retries: gateway.retries,

    latency: gateway.successful_attempts > 0
      ? gateway.average_latency_ms
      : null,

    inputTokens: gateway.prompt_tokens,
    outputTokens: gateway.completion_tokens,
  }));

  const totalTokens = providers.reduce(
    (sum, provider) =>
      sum + provider.inputTokens + provider.outputTokens,
    0
  );

  const totalRetries = providers.reduce(
    (sum, provider) => sum + provider.retries,
    0
  );

  const totalFailures = providers.reduce(
    (sum, provider) => sum + provider.failed,
    0
  );

  const sandbox = metrics.sandbox;

  return (
    <section className="mt-10">

      <h2 className="text-xl font-semibold">
        Infrastructure observability
      </h2>

      <p className="mt-1 text-sm text-zinc-500">
        Runtime metrics since the current process started.
      </p>

      <div className="mt-5 grid gap-4 sm:grid-cols-3">

        {[
          {
            label: "Reported tokens",
            value: totalTokens,
          },
          {
            label: "Provider retries",
            value: totalRetries,
          },
          {
            label: "Failed attempts",
            value: totalFailures,
          },
        ].map(({ label, value }) => (
          <div
            key={label}
            className="rounded-xl border border-zinc-800 bg-zinc-900/40 p-5"
          >
            <p className="text-sm text-zinc-500">
              {label}
            </p>

            <p className="mt-3 text-2xl font-semibold tabular-nums">
              {value.toLocaleString()}
            </p>
          </div>
        ))}

      </div>

      <div className="mt-5 grid gap-4 lg:grid-cols-2">

        <ChartCard title="Average provider latency (ms)">

          <BarChart data={providers}>

            <CartesianGrid
              stroke="#27272a"
              vertical={false}
              strokeDasharray="3 3"
            />

            <XAxis dataKey="name" stroke="#71717a" />
            <YAxis stroke="#71717a" />

            <Tooltip
              contentStyle={tooltipStyle}
              cursor={{ fill: "#27272a" }}
            />

            <Bar
              dataKey="latency"
              name="Average latency"
              fill="#a3e635"
              radius={[5, 5, 0, 0]}
              maxBarSize={65}
              isAnimationActive={false}
            />

          </BarChart>

        </ChartCard>


        <ChartCard title="Reported token consumption">

          <BarChart data={providers}>

            <CartesianGrid
              stroke="#27272a"
              vertical={false}
            />

            <XAxis dataKey="name" stroke="#71717a" />
            <YAxis stroke="#71717a" />

            <Tooltip contentStyle={tooltipStyle} />

            <Legend />

            <Bar
              dataKey="inputTokens"
              name="Input tokens"
              stackId="tokens"
              fill="#60a5fa"
              isAnimationActive={false}
            />

            <Bar
              dataKey="outputTokens"
              name="Output tokens"
              stackId="tokens"
              fill="#a3e635"
              radius={[5, 5, 0, 0]}
              isAnimationActive={false}
            />

          </BarChart>

        </ChartCard>


        <ChartCard title="Provider request outcomes">

          <BarChart data={providers}>

            <CartesianGrid
              stroke="#27272a"
              vertical={false}
            />

            <XAxis dataKey="name" stroke="#71717a" />

            <YAxis
              stroke="#71717a"
              allowDecimals={false}
            />

            <Tooltip contentStyle={tooltipStyle} />

            <Legend />

            <Bar
              dataKey="successful"
              name="Successful attempts"
              fill="#34d399"
              radius={[4, 4, 0, 0]}
              isAnimationActive={false}
            />

            <Bar
              dataKey="failed"
              name="Failed attempts"
              fill="#f87171"
              radius={[4, 4, 0, 0]}
              isAnimationActive={false}
            />

          </BarChart>

        </ChartCard>


        <div className="rounded-xl border border-zinc-800 bg-zinc-900/40 p-5">

          <h3 className="mb-6 text-sm font-medium">
            Runtime resources
          </h3>

          <div className="space-y-6">

            <ResourceBar
              label="Running worker services"
              used={metrics.running_workers}
              total={metrics.configured_workers}
            />

            <ResourceBar
              label="Occupied sandbox slots"
              used={sandbox.active_executions}
              total={sandbox.max_concurrency}
            />

            <ResourceBar
              label="Sandbox waiting queue"
              used={sandbox.waiting_executions}
              total={sandbox.max_queue_size}
            />

          </div>

          <div className="mt-6 space-y-3 border-t border-zinc-800 pt-5 text-sm">

            {[
              {
                label: "Completed sandbox executions",
                value: sandbox.completed_executions,
              },
              {
                label: "Peak occupied sandbox slots",
                value: sandbox.peak_active_executions,
              },
              {
                label: "Cancelled sandbox executions",
                value: sandbox.cancelled_executions,
              },
              {
                label: "Pending Redis deliveries",
                value: metrics.queue.pending_jobs,
              },
              {
                label: "Redis stream entries",
                value: metrics.queue.stream_length,
              },
              {
                label: "Reconciler",
                value: metrics.reconciler_running
                  ? "Running"
                  : "Stopped",
              },
            ].map(({ label, value }) => (
              <div
                key={label}
                className="flex justify-between gap-4"
              >
                <span className="text-zinc-400">
                  {label}
                </span>

                <span className="tabular-nums">
                  {value}
                </span>
              </div>
            ))}

          </div>

        </div>

      </div>

    </section>
  );
}
