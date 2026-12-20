import { Plus } from "lucide-react";

import { Button, Dot } from "./ui";
import { cn } from "../lib/format";
import { useNow } from "../hooks/useNow";
import ThemeToggle from "./themeToggle";

// A 3x3 dot grid that spells an H: the harness, and the grid of agents it holds
function Mark() {
  const lit = new Set([0, 2, 3, 4, 5, 6, 8]);

  return (
    <svg width="22" height="22" viewBox="0 0 22 22" aria-hidden="true">
      {Array.from({ length: 9 }, (_, i) => (
        <circle
          key={i}
          cx={4 + (i % 3) * 7}
          cy={4 + Math.floor(i / 3) * 7}
          r="2.1"
          fill="currentColor"
          opacity={lit.has(i) ? 1 : 0.18}
        />
      ))}
    </svg>
  );
}

function LiveStatus({ query }) {
  const now = useNow(1000);
  const age = query.dataUpdatedAt ? now - query.dataUpdatedAt : null;

  let tone = "ok";
  let text = "Live";

  if (query.isError) {
    tone = "bad";
    text = "Disconnected";
  } else if (age === null) {
    tone = "idle";
    text = "Connecting";
  } else if (age > 8000) {
    tone = "wait";
    text = "Delayed";
  }

  return (
    <span
      className="hidden items-center gap-2 text-[13px] text-fg-2 sm:inline-flex"
      title={
        query.dataUpdatedAt
          ? `Last updated ${new Date(query.dataUpdatedAt).toLocaleTimeString()}`
          : "No data yet"
      }
    >
      <Dot tone={tone} />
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
    <header className="sticky top-0 z-30 border-b border-line bg-canvas/85 backdrop-blur">
      <div className="mx-auto flex h-14 max-w-[1280px] items-center gap-8 px-5 sm:px-8">
        <a href="#/overview" className="flex items-center gap-2.5 text-fg">
          <Mark />
          <span className="text-[15px] tracking-[-0.01em]">
            <span className="font-semibold">Harness</span>
            <span className="font-light text-fg-2">100</span>
          </span>
        </a>

        <nav aria-label="Primary" className="flex h-full gap-1">
          {TABS.map((tab) => {
            const active = tab.view === view;
            return (
              <a
                key={tab.view}
                href={`#/${tab.view}`}
                aria-current={active ? "page" : undefined}
                className={cn(
                  "relative flex h-full items-center px-3 text-[14px] transition-colors",
                  active ? "text-fg" : "text-fg-3 hover:text-fg-2"
                )}
              >
                {tab.label}
                {active && (
                  <span className="absolute inset-x-3 bottom-0 h-0.5 rounded-full bg-fg" />
                )}
              </a>
            );
          })}
        </nav>

        <div className="ml-auto flex items-center gap-5">
          <LiveStatus query={metricsQuery} />
          <ThemeToggle/>
          <Button variant="primary" onClick={onNew}>
            <Plus size={15} strokeWidth={2.25} />
            New session 
          </Button>
        </div>
      </div>
    </header>
  );
}
