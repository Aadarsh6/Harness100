import { useMemo, useState } from "react";

import NewSessionDialog from "./components/NewSessionDialog";
import Overview from "./components/Overview";
import SessionDrawer from "./components/SessionDrawer";
import SessionsTable from "./components/SessionsTable";
import TopBar from "./components/TopBar";
import { SectionHeading } from "./components/ui";

import { useHashRoute } from "./hooks/useHashRoute";
import { useMetricsHistory } from "./hooks/useMetricsHistory";
import { useMetrics } from "./hooks/useRuntime";
import { normalizeMetrics } from "./lib/status";

export default function App() {
  const route = useHashRoute();
  const [composing, setComposing] = useState(false);

  const metricsQuery = useMetrics();
  const metrics = useMemo(
    () => normalizeMetrics(metricsQuery.data),
    [metricsQuery.data]
  );
  const samples = useMetricsHistory(metrics, metricsQuery.dataUpdatedAt);

  return (
    <div className="min-h-screen">
      <TopBar
        view={route.view}
        metricsQuery={metricsQuery}
        onNew={() => setComposing(true)}
      />

      <main className="mx-auto w-full max-w-[1280px] px-5 pb-24 pt-10 sm:px-8">
        {route.view === "overview" ? (
          <Overview
            metrics={metrics}
            samples={samples}
            query={metricsQuery}
            selectedId={route.sessionId}
            onSelect={route.openSession}
            onNew={() => setComposing(true)}
          />
        ) : (
          <>
            <SectionHeading
              title="Sessions"
              description="Every agent session, newest first. Select one to see what the agent did."
            />
            <SessionsTable
              selectedId={route.sessionId}
              onSelect={route.openSession}
              onNew={() => setComposing(true)}
            />
          </>
        )}
      </main>

      {route.sessionId && (
        <SessionDrawer
          key={route.sessionId}
          sessionId={route.sessionId}
          onClose={route.closeSession}
        />
      )}

      {composing && (
        <NewSessionDialog
          onClose={() => setComposing(false)}
          onOpenSession={(id) => {
            setComposing(false);
            route.openSession(id);
          }}
        />
      )}
    </div>
  );
}
