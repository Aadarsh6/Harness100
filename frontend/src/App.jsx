import InfrastructureMetrics from "./components/InfrastructureMetrics";
import { useState } from "react";

import {
  Terminal,
  Server,
  Layers,
  Activity,
  Container,
} from "lucide-react";

import SessionDetails from "./components/SessionDetails";
import SessionForm from "./components/SessionForm";
import SessionsTable from "./components/SessionsTable";

import { useMetrics } from "./hooks/useRuntime";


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

  const metrics = metricsQuery.data ?? null;

  const error = metricsQuery.error?.message ?? null;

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

        <InfrastructureMetrics metrics={metrics} />

<SessionForm />

<SessionsTable
  selectedSessionId={selectedSessionId}
  onSelect={setSelectedSessionId}
/>

{selectedSessionId && (
  <SessionDetails
    key={selectedSessionId}
    sessionId={selectedSessionId}
    onClose={() => setSelectedSessionId(null)}
  />
)}

        {/* Agent submission */}

        <SessionForm />

        {/* Session listing, filtering and pagination */}

        <SessionsTable
          selectedSessionId={selectedSessionId}
          onSelect={setSelectedSessionId}
        />

        {/* Selected session inspector */}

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
