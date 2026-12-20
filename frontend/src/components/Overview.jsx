import { WifiOff } from "lucide-react";

import ActivityCharts from "./ActivityCharts";
import Pipeline from "./Pipeline";
import ProviderTable from "./ProviderTable";
import SessionHealth from "./SessionHealth";
import SessionsTable from "./SessionsTable";
import StatusHero from "./StatusHero";
import { SectionHeading } from "./ui";
import { deriveHealth } from "../lib/status";
import { useSessions } from "../hooks/useRuntime";

export default function Overview({ metrics, samples, query, selectedId, onSelect, onNew }) {
  const error = query.error?.message ?? null;
  const health = deriveHealth(metrics, error);
  const recent = useSessions({ limit: 100 }).data?.items ?? [];
  const running = recent.filter((s) => s.status === "running").length;

  return (
    <div className="space-y-16">
      <div className="space-y-10">
        {metrics && error && (
          <div
            role="alert"
            className="flex items-center gap-3 border-l-2 border-wait bg-panel px-4 py-3 text-[13px]"
          >
            <WifiOff size={16} className="shrink-0 text-wait" />
            Lost contact with the runtime. Showing the last data received, and retrying.
          </div>
        )}

        <StatusHero
          health={health}
          running={running}
          onRetry={() => query.refetch()}
          retrying={query.isFetching}
        />

        {metrics && <Pipeline metrics={metrics} samples={samples} />}
      </div>

      {metrics && (
        <>
          <SessionHealth onSelect={onSelect} />

          <section>
            <SectionHeading
              title="Recent sessions"
              action={
                <a
                  href="#/sessions"
                  className="text-[13px] text-fg-2 underline decoration-line-strong underline-offset-4 hover:text-fg"
                >
                  See all sessions
                </a>
              }
            />
            <SessionsTable compact selectedId={selectedId} onSelect={onSelect} onNew={onNew} />
          </section>

          <section><ActivityCharts samples={samples} /></section>
          <section><ProviderTable metrics={metrics} /></section>
        </>
      )}
    </div>
  );
}