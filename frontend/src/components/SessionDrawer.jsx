import { useMemo, useRef, useState } from "react";
import { X, Terminal } from "lucide-react";

import { Button, CodeBlock, CopyButton, Dot, Meter, StatusBadge } from "./ui";
import { useCancelSession, useSession } from "../hooks/useRuntime";
import { useDialog } from "../hooks/useDialog";
import { useNow } from "../hooks/useNow";
import { cn, fmtDuration, timeAgo, titleCase } from "../lib/format";
import { STATUS, TERMINAL } from "../lib/status";
import CitationValidation from "./CitationValidation";
import ResearchReport from "./ResearchReport";
import ReportExport from "./ReportExport";

function parseJSON(value) {
  if (typeof value !== "string") return value;
  try {
    return JSON.parse(value);
  } catch {
    return value;
  }
}

/** Pairs every tool call with the tool message that answered it. */
function buildSteps(messages) {
  const results = new Map();
  for (const m of messages) {
    if (m.role === "tool") results.set(m.tool_call_id, m);
  }

  const used = new Set();
  const steps = [];

  for (const m of messages) {
    if (m.role !== "assistant") continue;

    const calls = (m.tool_calls ?? []).map((call) => {
      const result = results.get(call.id);
      if (result) used.add(call.id);
      return { call, result };
    });

    steps.push({ message: m, calls });
  }

  const orphans = messages.filter(
    (m) => m.role === "tool" && !used.has(m.tool_call_id)
  );

  return { steps, orphans };
}

function Args({ value }) {
  if (value == null || value === "") return null;

  if (typeof value === "object" && !Array.isArray(value)) {
    const entries = Object.entries(value);
    if (!entries.length) return null;

    return (
      <div className="space-y-2">
        {entries.map(([key, v]) =>
          typeof v === "string" && (v.includes("\n") || v.length > 48) ? (
            <CodeBlock key={key} label={key} value={v} />
          ) : (
            <p key={key} className="flex gap-3 text-[13px]">
              <span className="text-fg-3">{key}</span>
              <span className="break-all font-mono text-[12px]">
                {typeof v === "string" ? v : JSON.stringify(v)}
              </span>
            </p>
          )
        )}
      </div>
    );
  }

  return <CodeBlock label="Arguments" value={value} />;
}

function ToolResult({ message }) {
  const result = parseJSON(message.content);
  const isSandbox =
    result && typeof result === "object" && "container_name" in result;

  if (!isSandbox) return <CodeBlock label="Result" value={result} />;

  const ok = result.status === "success";

  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center gap-x-5 gap-y-1 text-[13px]">
        <span
          className={cn("inline-flex items-center gap-2", ok ? "text-ok" : "text-bad")}
        >
          <Dot tone={ok ? "ok" : "bad"} />
          {titleCase(result.status ?? "unknown")}
        </span>
        <span className="text-fg-3">
          Exit code{" "}
          <span className="tabular-nums text-fg">{result.exit_code ?? "n/a"}</span>
        </span>
        <span className="font-mono text-xs text-fg-3">{result.container_name}</span>
      </div>

      <CodeBlock label="Output" value={result.stdout || "(no output)"} />

      {result.stderr && <CodeBlock label="Errors" tone="bad" value={result.stderr} />}

      <details>
        <summary className="cursor-pointer text-xs text-fg-3 hover:text-fg-2">
          Show raw response
        </summary>
        <div className="mt-2">
          <CodeBlock label="JSON" value={result} />
        </div>
      </details>
    </div>
  );
}

function ToolCall({ call, result }) {
  return (
    <div className="mt-3 overflow-hidden rounded-lg border border-line bg-raised/40">
      <div className="flex items-center gap-2 border-b border-line px-3 py-2">
        <Terminal size={14} className="text-fg-3" />
        <span className="font-mono text-[13px]">{call.function?.name ?? "tool"}</span>
      </div>

      <div className="space-y-3 p-3">
        <Args value={parseJSON(call.function?.arguments)} />

        {result ? (
          <ToolResult message={result} />
        ) : (
          <p className="text-[13px] text-fg-3">No result recorded yet.</p>
        )}
      </div>
    </div>
  );
}

function TimelineItem({ marker, title, children, last }) {
  return (
    <li
      className={cn(
        "relative ml-3 border-l pl-9",
        last ? "border-transparent pb-0" : "border-line pb-8"
      )}
    >
      <span className="absolute -left-3 top-0 grid size-6 place-items-center rounded-full border border-line-strong bg-panel text-xs tabular-nums text-fg-2">
        {marker}
      </span>
      <p className="text-[14px] font-medium leading-6">{title}</p>
      {children}
    </li>
  );
}

function Step({ index, step, last }) {
  const { message, calls } = step;
  const text = typeof message.content === "string" ? message.content.trim() : "";
  const parsed = text ? parseJSON(text) : null;

  const title = calls.length
    ? `Called ${calls.map(({ call }) => call.function?.name ?? "tool").join(", ")}`
    : "Final response";

  return (
    <TimelineItem marker={index} title={title} last={last}>
      {text &&
        (parsed && typeof parsed === "object" ? (
          <div className="mt-2">
            <CodeBlock label="Model reply" value={parsed} />
          </div>
        ) : (
          <p className="mt-1.5 max-w-[68ch] whitespace-pre-wrap text-[14px] leading-relaxed text-fg-2">
            {text}
          </p>
        ))}

      {calls.map(({ call, result }) => (
        <ToolCall key={call.id} call={call} result={result} />
      ))}
    </TimelineItem>
  );
}

function Stat({ label, children }) {
  return (
    <div className="bg-panel p-3.5">
      <p className="text-xs text-fg-3">{label}</p>
      <div className="mt-1.5 text-[15px]">{children}</div>
    </div>
  );
}

const ANSWER_KEYS = ["final_answer", "answer", "output", "response", "content", "message", "summary"];

export default function SessionDrawer({ sessionId, onClose }) {
  const panel = useRef(null);
  const closeButton = useRef(null);
  useDialog(panel, onClose, closeButton);

  const query = useSession(sessionId);
  const cancel = useCancelSession();
  const [confirming, setConfirming] = useState(false);
  const now = useNow(1000);

  const session = query.data;
  const terminal = TERMINAL.includes(session?.status);
  const canCancel = ["queued", "running"].includes(session?.status);

  const { steps, orphans } = useMemo(
    () => buildSteps(session?.messages ?? []),
    [session?.messages]
  );

  const duration = session
    ? terminal
      ? new Date(session.updated_at) - new Date(session.created_at)
      : now - new Date(session.created_at)
    : null;

  const result = session?.result;
  const answerKey =
    result && typeof result === "object"
      ? ANSWER_KEYS.find((k) => typeof result[k] === "string" && result[k].trim())
      : null;

  return (
    <div
      className="anim-fade fixed inset-0 z-50 flex justify-end bg-black/55"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
    >
      <aside
        ref={panel}
        role="dialog"
        aria-modal="true"
        aria-label="Session details"
        className="anim-drawer h-full w-full max-w-[780px] overflow-y-auto border-l border-line bg-panel"
      >
        <div className="sticky top-0 z-10 flex items-center justify-between border-b border-line bg-panel/95 px-6 py-3 backdrop-blur">
          <div className="flex items-center gap-4">
            {session ? <StatusBadge status={session.status} /> : <span className="text-[13px] text-fg-3">Session</span>}
            {session && !terminal && (
              <span className="text-xs text-fg-3">Updating live</span>
            )}
          </div>

          <button
            ref={closeButton}
            type="button"
            onClick={onClose}
            aria-label="Close session details"
            className="grid size-8 place-items-center rounded-lg text-fg-2 transition-colors hover:bg-raised hover:text-fg"
          >
            <X size={18} />
          </button>
        </div>

        <div className="px-6 pb-12 pt-6">
          {query.isPending && <p className="text-fg-3">Loading session…</p>}

          {query.isError && (
            <p role="alert" className="text-bad">
              {query.error.message}
            </p>
          )}

          {session && (
            <>
              <h2 className="max-w-[60ch] text-[22px] font-medium leading-snug tracking-[-0.01em]">
                {session.task}
              </h2>

              <p className="mt-2 flex items-center gap-1 font-mono text-xs text-fg-3">
                <span className="break-all">{session.session_id}</span>
                <CopyButton text={session.session_id} label="Copy session ID" />
              </p>

              {session.agent_type && (
  <div className="mt-3 flex items-center gap-2">
    <span className="text-xs text-fg-3">
      Agent
    </span>

    <span className="rounded-md border border-line bg-raised px-2.5 py-1 text-xs text-fg">
      {titleCase(session.agent_type)}
      {" · v"}
      {session.agent_version}
    </span>
  </div>
)}

              {canCancel && !cancel.isSuccess && (
                <div className="mt-5">
                  {!confirming ? (
                    <Button variant="danger" onClick={() => setConfirming(true)}>
                      Cancel session
                    </Button>
                  ) : (
                    <div className="anim-rise flex flex-wrap items-center gap-3 rounded-lg border border-bad/30 bg-bad/5 p-3">
                      <p className="text-[13px]">Cancel this session? This can't be undone.</p>
                      <div className="flex gap-2">
                        <Button
                          variant="danger"
                          disabled={cancel.isPending}
                          onClick={() => cancel.mutate(sessionId)}
                        >
                          {cancel.isPending ? "Cancelling…" : "Yes, cancel session"}
                        </Button>
                        <Button
                          variant="ghost"
                          disabled={cancel.isPending}
                          onClick={() => setConfirming(false)}
                        >
                          Keep running
                        </Button>
                      </div>
                    </div>
                  )}
                </div>
              )}

              {cancel.isError && (
                <p role="alert" className="mt-3 text-[13px] text-bad">
                  {cancel.error.message}
                </p>
              )}

              {cancel.isSuccess && (
                <p className="mt-4 text-[13px] text-wait">
                  Cancellation recorded. The sandbox may take a moment to clean up.
                </p>
              )}

              <div className="mt-6 grid grid-cols-2 gap-px overflow-hidden rounded-lg border border-line bg-line sm:grid-cols-4">
                <Stat label="Provider">
                  {session.provider_name ? (
                    titleCase(session.provider_name)
                  ) : (
                    <span className="text-fg-3">Not assigned</span>
                  )}
                </Stat>

                <Stat label="Steps">
                  <span className="tabular-nums">
                    {session.completed_steps} of {session.max_steps}
                  </span>
                  <Meter
                    value={session.completed_steps}
                    max={session.max_steps}
                    tone={STATUS[session.status]?.tone ?? "idle"}
                    className="mt-2"
                  />
                </Stat>

                <Stat label={terminal ? "Took" : "Running for"}>
                  <span className="tabular-nums">{fmtDuration(duration)}</span>
                </Stat>

                <Stat label="Created">
                  <span title={new Date(session.created_at).toLocaleString()}>
                    {timeAgo(session.created_at, now)}
                  </span>
                </Stat>
              </div>

              <details className="group mt-3">
                <summary className="inline-flex cursor-pointer items-center text-xs text-fg-3 hover:text-fg-2">
                  Consistency details
                </summary>
                <dl className="mt-2 grid max-w-sm grid-cols-[auto_1fr] gap-x-6 gap-y-1 text-[13px]">
                  <dt className="text-fg-3">Fencing token</dt>
                  <dd className="tabular-nums">{session.fencing_token}</dd>
                  <dt className="text-fg-3">Database version</dt>
                  <dd className="tabular-nums">{session.version}</dd>
                </dl>
              </details>

              {session.instructions && (
                <div className="mt-6">
                  <h3 className="text-[13px] font-medium text-fg-2">Instructions</h3>
                  <p className="mt-1.5 max-w-[68ch] whitespace-pre-wrap text-[14px] leading-relaxed text-fg-2">
                    {session.instructions}
                  </p>
                </div>
              )}

              <h3 className="mb-5 mt-10 text-[17px] font-semibold tracking-[-0.01em]">
                What the agent did
              </h3>

              <ol>
                <TimelineItem marker="•" title="Session created" last={false}>
                  <p className="mt-0.5 text-[13px] text-fg-3">
                    {new Date(session.created_at).toLocaleString()}
                  </p>
                </TimelineItem>

                {steps.map((step, i) => (
                  <Step
                    key={i}
                    index={i + 1}
                    step={step}
                    last={terminal && !orphans.length && i === steps.length - 1}
                  />
                ))}

                {orphans.map((m, i) => (
                  <TimelineItem
                    key={m.tool_call_id ?? i}
                    marker="•"
                    title="Tool response"
                    last={terminal && i === orphans.length - 1}
                  >
                    <div className="mt-2">
                      <ToolResult message={m} />
                    </div>
                  </TimelineItem>
                ))}

                {!terminal && (
                  <TimelineItem marker="…" title="" last>
                    <p className="flex items-center gap-2 text-[14px] leading-6 text-fg-2">
                      <Dot tone="run" pulse />
                      {session.status === "queued"
                        ? "Waiting for a worker to pick this up."
                        : "Waiting for the next step."}
                    </p>
                  </TimelineItem>
                )}
              </ol>

              {terminal && steps.length === 0 && (
                <p className="text-[13px] text-fg-3">
                  This session ended before any step was committed.
                </p>
              )}

{result && (
  <div className="mt-8 rounded-lg border border-line bg-sunken p-5">

    <h3 className="text-[15px] font-medium">
      Final result
    </h3>

    {result.status && (
      <p className="mt-1 text-[13px] text-fg-2">
        Outcome: {String(result.status)}
      </p>
    )}

    <CitationValidation
      validation={result.citation_validation}
    />

    {session.agent_type === "research" &&
  session.status === "completed" &&
  answerKey && (
    <ReportExport
      session={session}
      content={result[answerKey]}
    />
  )}

{answerKey && (
  session.agent_type === "research" ? (
    <ResearchReport content={result[answerKey]} />
  ) : (
    <p className="mt-3 max-w-[68ch] whitespace-pre-wrap text-[15px] leading-relaxed">
      {result[answerKey]}
    </p>
  )
)}

    <details className="mt-3" open={!answerKey}>
      <summary className="cursor-pointer text-xs text-fg-3 hover:text-fg-2">
        {answerKey ? "Show full result" : "Result data"}
      </summary>

      <div className="mt-2">
        <CodeBlock label="JSON" value={result} />
      </div>
    </details>

  </div>
)}

              <p className="mt-8 text-xs text-fg-3">
                Last updated {new Date(session.updated_at).toLocaleString()}
              </p>
            </>
          )}
        </div>
      </aside>
    </div>
  );
}
