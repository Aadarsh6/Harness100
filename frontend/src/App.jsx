import { useState } from "react";
import SessionDetails from "./components/SessionDetails";
import {
  Terminal,
  Server,
  Layers,
  Activity,
  Container,
} from "lucide-react";

import SessionForm from "./components/SessionForm";

import {
  useMetrics,
  useSessions,
} from "./hooks/useRuntime";

function MetricCard({ title, value, icon: Icon }) {
  return (
    <div className="rounded-xl border border-zinc-800 bg-zinc-900/50 p-5">
      <div className="flex items-center justify-between text-zinc-400">
        <span className="text-sm">{title}</span>
        <Icon size={18} />
      </div>

      <div className="mt-4 text-3xl font-semibold tabular-nums">
        {value}
      </div>
    </div>
  );
}

export default function App() {

  const [selectedSessionId, setSelectedSessionId] =
    useState(null);

const metricsQuery = useMetrics();

const sessionsQuery = useSessions({
  limit: 10,
});

const metrics = metricsQuery.data ?? null;

const sessions = sessionsQuery.data?.items ?? [];

const error =
  metricsQuery.error?.message ??
  sessionsQuery.error?.message ??
  null;

  const requests = Object.values(
    metrics?.gateways ?? {}
  ).reduce(
    (total, gateway) => total + gateway.total_attempts,
    0
  );

  return (
    <div className="min-h-screen">

      <header className="border-b border-zinc-800 px-8 py-5">
        <div className="mx-auto flex max-w-7xl items-center justify-between">

          <div className="flex items-center gap-3">
            <Terminal className="text-lime-400" />

            <h1 className="text-xl font-semibold">
              Harness100
            </h1>
          </div>

          <span className="text-sm text-zinc-400">
            Agent Runtime
          </span>

        </div>
      </header>

      <main className="mx-auto max-w-7xl px-8 py-10">

        <h2 className="text-3xl font-semibold">
          Runtime overview
        </h2>

        <p className="mt-2 text-zinc-500">
          Distributed execution and infrastructure metrics
        </p>

        {error && (
          <div className="mt-6 rounded-lg border border-red-900 p-4 text-red-400">
            {error}
          </div>
        )}

        {!metrics && !error && (
          <p className="mt-8 text-zinc-500">
            Connecting to runtime...
          </p>
        )}

        {metrics && (
          <div className="mt-8 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">

            <MetricCard
              title="Running workers"
              value={`${metrics.running_workers}/${metrics.configured_workers}`}
              icon={Server}
            />

            <MetricCard
              title="Pending jobs"
              value={metrics.queue.pending_jobs}
              icon={Layers}
            />

            <MetricCard
              title="Provider requests"
              value={requests}
              icon={Activity}
            />

            <MetricCard
              title="Sandbox executions"
              value={metrics.sandbox.completed_executions}
              icon={Container}
            />

          </div>
        )}
          <SessionForm />
        <section className="mt-10">

          <h2 className="mb-4 text-xl font-medium">
            Recent sessions
          </h2>

          <div className="overflow-x-auto rounded-xl border border-zinc-800">

            <table className="w-full text-left text-sm">

              <thead className="bg-zinc-900 text-zinc-400">
                <tr>
                  <th className="p-4">Task</th>
                  <th className="p-4">Provider</th>
                  <th className="p-4">Status</th>
                  <th className="p-4">Steps</th>
                </tr>
              </thead>

              <tbody>
                {sessions.map((session) => (
                  <tr
                    key={session.session_id}
                    className="border-t border-zinc-800"
                  >
                    <td className="p-4">
  <button
    onClick={() =>
      setSelectedSessionId(session.session_id)
    }
    aria-expanded={
      selectedSessionId === session.session_id
    }
    className="text-left hover:text-lime-400 hover:underline"
  >
    {session.task}
  </button>
</td>

                    <td className="p-4 text-zinc-400">
                      {session.provider_name ?? "Unassigned"}
                    </td>

                    <td className="p-4">
                      <span className={
                        session.status === "completed"
                          ? "text-emerald-400"
                          : session.status === "failed"
                            ? "text-red-400"
                            : "text-zinc-400"
                      }>
                        {session.status}
                      </span>
                    </td>

                    <td className="p-4 tabular-nums">
                      {session.completed_steps}/{session.max_steps}
                    </td>
                  </tr>
                ))}
              </tbody>

            </table>

            {sessions.length === 0 && (
              <p className="p-6 text-center text-zinc-500">
                No sessions found
              </p>
            )}

          </div>

        </section>
        {selectedSessionId && (
  <SessionDetails
    key={selectedSessionId}
    sessionId={selectedSessionId}
    onClose={() => setSelectedSessionId(null)}
  />
)}
      </main>
    </div>
  );
}
