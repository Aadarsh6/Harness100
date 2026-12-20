import { SectionHeading } from "./ui";
import { useSessions } from "../hooks/useRuntime";
import { fmtInt, titleCase } from "../lib/format";
import { STATUS, TONES } from "../lib/status";

const ORDER = Object.keys(STATUS);
const STRIP = 48;

/** How recent sessions ended: success rate, outcome mix, and a clickable run history. */
export default function SessionHealth({ onSelect }) {
  const { data } = useSessions({ limit: 100 });
  const items = data?.items ?? [];

  if (items.length === 0) return null;

  const counts = {};
  for (const s of items) counts[s.status] = (counts[s.status] ?? 0) + 1;

  const done = counts.completed ?? 0;
  const finished = done + (counts.failed ?? 0);
  const rate = finished > 0 ? Math.round((done / finished) * 100) : null;

  const present = ORDER.filter((k) => counts[k]);
  const history = items.slice(0, STRIP).reverse(); // oldest on the left

  return (
    <section>
      <SectionHeading
        title="Session outcomes"
        description={`The last ${items.length} sessions. Select a square to open that run.`}
      />

      <div className="grid gap-8 border-t border-fg pt-6 lg:grid-cols-[220px_minmax(0,1fr)] lg:gap-12">
        <div>
          <p className="font-serif text-[56px] leading-none tracking-[-0.02em] tabular-nums">
            {rate === null ? "–" : `${rate}%`}
          </p>
          <p className="mt-2 max-w-[24ch] text-[13px] text-fg-2">
            {rate === null
              ? "No finished sessions yet."
              : `of ${fmtInt(finished)} finished sessions completed successfully.`}
          </p>
        </div>

        <div className="min-w-0">
          <div
            role="img"
            aria-label={present.map((k) => `${counts[k]} ${k}`).join(", ")}
            className="flex h-3 gap-px bg-line"
          >
            {present.map((k) => (
              <span
                key={k}
                className={TONES[STATUS[k].tone].bg}
                style={{ flexGrow: counts[k] }}
              />
            ))}
          </div>

          <ul className="mt-3 flex flex-wrap gap-x-6 gap-y-1">
            {present.map((k) => (
              <li key={k} className="flex items-center gap-2 text-[13px]">
                <span className={`size-2 rounded-full ${TONES[STATUS[k].tone].bg}`} />
                <span className="text-fg-2">{titleCase(k)}</span>
                <span className="tabular-nums">{counts[k]}</span>
              </li>
            ))}
          </ul>

          <p className="mb-2 mt-7 text-[13px] text-fg-3">Run history, oldest to newest</p>
          <div className="flex gap-1">
            {history.map((s) => (
              <button
                key={s.session_id}
                type="button"
                onClick={() => onSelect(s.session_id)}
                title={`${titleCase(s.status)}: ${s.task}`}
                aria-label={`${titleCase(s.status)} session: ${s.task}`}
                className={`h-9 min-w-[4px] flex-1 transition-opacity hover:opacity-70 ${
                  TONES[STATUS[s.status]?.tone ?? "idle"].bg
                }`}
              />
            ))}
          </div>
        </div>
      </div>
    </section>
  );
}