import { Plus } from "lucide-react";

import { Button, Dot } from "./ui";
import ThemeToggle from "./themeToggle"; 
import { cn } from "../lib/format";
import { useNow } from "../hooks/useNow";

function LiveStatus({ query }) {
  const now = useNow(1000);
  const age = query.dataUpdatedAt ? now - query.dataUpdatedAt : null;

  let tone = "ok";
  let text = "Live";
  if (query.isError) { tone = "bad"; text = "Disconnected"; }
  else if (age === null) { tone = "idle"; text = "Connecting"; }
  else if (age > 8000) { tone = "wait"; text = "Delayed"; }

  return (
    <span
      className="hidden items-center gap-2 text-[13px] text-fg-2 sm:inline-flex"
      title={query.dataUpdatedAt ? `Last updated ${new Date(query.dataUpdatedAt).toLocaleTimeString()}` : "No data yet"}
    >
      <Dot tone={tone} pulse={tone === "ok"} />
      {text}
    </span>
  );
}

const TABS = [
  { view: "overview", label: "Overview" },
  { view: "sessions", label: "Sessions" },
];

export default function TopBar({ view, metricsQuery, onNew }) {
  return (
    <header className="sticky top-0 z-30 border-b border-line bg-canvas">
      <div className="mx-auto flex h-14 max-w-[1280px] items-center gap-6 px-5 sm:gap-8 sm:px-8">
        <a href="#/overview" className="font-serif text-[22px] leading-none tracking-[-0.01em] text-fg">
          <span className="font-medium">Harness</span>
          <span className="text-acc">100</span>
        </a>

        <nav aria-label="Primary" className="flex h-full gap-5">
          {TABS.map((tab) => {
            const active = tab.view === view;
            return (
              <a
                key={tab.view}
                href={`#/${tab.view}`}
                aria-current={active ? "page" : undefined}
                className={cn(
                  "-mb-px flex h-full items-center border-b-2 text-[14px] transition-colors",
                  active ? "border-fg text-fg" : "border-transparent text-fg-3 hover:text-fg-2"
                )}
              >
                {tab.label}
              </a>
            );
          })}
        </nav>

        <div className="ml-auto flex items-center gap-4">
          <LiveStatus query={metricsQuery} />
          <ThemeToggle />
          <Button variant="primary" onClick={onNew}>
            <Plus size={15} strokeWidth={2.25} />
            <span className="hidden sm:inline">New session</span>
          </Button>
        </div>
      </div>
    </header>
  );
}