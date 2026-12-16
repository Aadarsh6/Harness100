import { WifiOff } from "lucide-react";

import ActivityCharts from "./ActivityCharts";
import Pipeline from "./Pipeline";
import ProviderTable from "./ProviderTable";
import SessionsTable from "./SessionsTable";
import StatusHero from "./StatusHero";
import { SectionHeading } from "./ui";
import { deriveHealth } from "../lib/status";

export default function Overview({
  metrics,
  samples,
  query,
  selectedId,
  onSelect,
  onNew,
}) {
  const error = query.error?.message ?? null;
  const health = deriveHealth(metrics, error);

  return (
    <div className="space-y-14">
      <div className="space-y-8">
        {metrics && error && (
          <div
            role="alert"
            className="flex items-center gap-3 rounded-lg border border-wait/30 bg-wait/5 px-4 py-3 text-[13px]"
          >
            <WifiOff size={16} className="shrink-0 text-wait" />
            Lost contact with the runtime. Showing the last data received, and retrying.
          </div>
        )}

        <StatusHero
          health={health}
          onRetry={() => query.refetch()}
          retrying={query.isFetching}
        />

        {metrics && <Pipeline metrics={metrics} samples={samples} />}
      </div>

      {metrics && (
        <>
          <section>
            <SectionHeading
              title="Recent sessions"
              action={
                <a
                  href="#/sessions"
                  className="text-[13px] text-fg-2 underline decoration-line-strong underline-offset-4 transition-colors hover:text-fg"
                >
                  See all sessions
                </a>
              }
            />
            <SessionsTable
              compact
              selectedId={selectedId}
              onSelect={onSelect}
              onNew={onNew}
            />
          </section>

          <section>
            <ActivityCharts samples={samples} />
          </section>

          <section>
            <ProviderTable metrics={metrics} />
          </section>
        </>
      )}
    </div>
  );
}
