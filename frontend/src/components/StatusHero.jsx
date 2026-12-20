import { RotateCw } from "lucide-react";

import { Button, Dot } from "./ui";

const TONE = {
  healthy: "ok",
  degraded: "wait",
  critical: "bad",
  offline: "bad",
  connecting: "idle",
};

export default function StatusHero({ health, onRetry, retrying }) {
  const notes = [...health.issues, ...(health.providerWarnings ?? [])];

  return (
    <section aria-live="polite" className="pt-4 sm:pt-10">
      <p className="flex items-center gap-2 text-[13px] text-fg-2">
        <Dot tone={TONE[health.level]} pulse={health.level === "healthy"} />
        Runtime
      </p>

      <h1 className="mt-4 max-w-[20ch] font-serif text-[clamp(36px,5.2vw,64px)] font-normal leading-[1.05] tracking-[-0.02em]">
        {health.headline}
      </h1>

      <p className="mt-4 max-w-[62ch] text-[15px] text-fg-2">{health.summary}</p>

      {notes.length > 0 && (
        <ul className="mt-6 max-w-[70ch] space-y-2 border-l-2 border-wait pl-4">
          {notes.map((note) => (
            <li key={note} className="text-[14px] text-fg-2">
              {note}
            </li>
          ))}
        </ul>
      )}

      {health.level === "offline" && (
        <Button className="mt-6" onClick={onRetry} disabled={retrying}>
          <RotateCw size={14} className={retrying ? "animate-spin" : ""} />
          Try again
        </Button>
      )}
    </section>
  );
}