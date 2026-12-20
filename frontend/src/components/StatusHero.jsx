import { RotateCw } from "lucide-react";

import { Button, K } from "./ui";

function headline(level, running) {
  const em = (t) => <em className="italic text-acc">{t}</em>;
  switch (level) {
    case "healthy":
      return running > 0 ? (
        <>{running} {running === 1 ? "session" : "sessions"} in motion, {em("nothing")} in trouble.</>
      ) : (
        <>All quiet. The runtime is {em("ready")} for work.</>
      );
    case "degraded":
      return <>Running with {em("reduced")} capacity.</>;
    case "critical":
      return <>Nothing is {em("processing")} work.</>;
    case "offline":
      return <>Can’t {em("reach")} the runtime.</>;
    default:
      return <>Connecting to the runtime…</>;
  }
}

export default function StatusHero({ health, running = 0, onRetry, retrying }) {
  const notes = [...health.issues, ...(health.providerWarnings ?? [])];

  return (
    <section aria-live="polite" className="pb-2 pt-8 sm:pt-14">
      <K>Runtime status</K>

      <h1 className="mt-4 max-w-[17em] font-serif text-[clamp(34px,5.4vw,60px)] font-normal leading-[1.06] tracking-[-0.02em]">
        {headline(health.level, running)}
      </h1>

      <p className="mt-4 max-w-[62ch] text-[15px] text-fg-2">{health.summary}</p>

      {notes.length > 0 && (
        <ul className="mt-6 max-w-[70ch] space-y-2 border-l-2 border-wait pl-4">
          {notes.map((note) => (
            <li key={note} className="text-[14px] text-fg-2">{note}</li>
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