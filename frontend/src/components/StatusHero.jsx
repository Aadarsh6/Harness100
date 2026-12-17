import { TriangleAlert, RotateCw } from "lucide-react";

import { Button } from "./ui";
import { cn } from "../lib/format";
import { TONES } from "../lib/status";

const LEVEL_TONE = {
  healthy: "ok",
  degraded: "wait",
  critical: "bad",
  offline: "bad",
  connecting: "idle",
};

export default function StatusHero({ health, onRetry, retrying }) {
  const tone = LEVEL_TONE[health.level];

  return (
    <section aria-live="polite">
      <div className="flex items-start gap-4">
        <span
          aria-hidden="true"
          className={cn("mt-[13px] size-3 shrink-0 rounded-full", TONES[tone].bg)}
        />

        <div className="min-w-0">
          <h1 className="text-[28px] font-light leading-[1.15] tracking-[-0.02em] sm:text-[34px]">
            {health.headline}
          </h1>

          <p className="mt-2 max-w-[64ch] text-[15px] text-fg-2">
            {health.summary}
          </p>

{health.providerWarnings?.length > 0 && (
  <div className="mt-4 rounded-lg border border-wait/20 bg-wait/5 p-3">

    <p className="text-[13px] font-medium text-wait">
      Provider reliability
    </p>

    <ul className="mt-2 space-y-2">
      {health.providerWarnings.map((warning) => (
        <li
          key={warning}
          className="flex gap-2.5 text-[13px] text-fg-2"
        >
          <TriangleAlert
            size={15}
            className="mt-0.5 shrink-0 text-wait"
          />

          <span>{warning}</span>
        </li>
      ))}
    </ul>

  </div>
)}

          {health.level === "offline" && (
            <Button className="mt-5" onClick={onRetry} disabled={retrying}>
              <RotateCw size={14} className={retrying ? "animate-spin" : ""} />
              Try again
            </Button>
          )}
        </div>
      </div>
    </section>
  );
}
