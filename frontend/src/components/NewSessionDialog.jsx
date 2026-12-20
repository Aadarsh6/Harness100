import { useRef, useState } from "react";
import { LoaderCircle, X } from "lucide-react";

import { Button, Segmented } from "./ui";
import { useCreateSession, useProfiles } from "../hooks/useRuntime";
import { useDialog } from "../hooks/useDialog";
import { cn, titleCase } from "../lib/format";

const EXAMPLES = [
  "Calculate the sum of integers from 0 to 500.",
  "Calculate the sum of integers from 0 to 2500.",
];

const STEP_OPTIONS = [3, 5, 8, 10].map((n) => ({ value: n, label: String(n) }));

const field =
  "w-full border border-line bg-sunken px-3 py-2.5 text-[15px] text-fg placeholder:text-fg-3 outline-none transition-colors focus:border-fg disabled:opacity-60";

const keyOf = (p) => `${p.name}:${p.version}`;

export default function NewSessionDialog({ onClose, onOpenSession }) {
  const dialog = useRef(null);
  const taskField = useRef(null);
  useDialog(dialog, onClose, taskField);

  const [task, setTask] = useState("");
  const [instructions, setInstructions] = useState("");
  const [maxSteps, setMaxSteps] = useState(5);
  const [profileKey, setProfileKey] = useState("");

  const profilesQuery = useProfiles();
  const profiles = profilesQuery.data ?? [];
  const selected = profiles.find((p) => keyOf(p) === profileKey) ?? profiles[0];

  const create = useCreateSession();
  const canSubmit =
    Boolean(task.trim()) && Boolean(selected) && !profilesQuery.isError && !create.isPending;

  function submit(event) {
    event.preventDefault();
    if (!canSubmit) return;

    // On success, go straight to the new session instead of showing a second screen.
    create.mutate(
      {
        task: task.trim(),
        instructions: instructions.trim() || null,
        agent_type: selected.name,
        agent_version: selected.version,
        max_steps: maxSteps,
      },
      { onSuccess: (session) => onOpenSession(session.session_id) }
    );
  }

  return (
    <div
      className="anim-fade fixed inset-0 z-50 overflow-y-auto bg-black/55 p-4 sm:pt-[9vh]"
      onMouseDown={(e) => e.target === e.currentTarget && onClose()}
    >
      <div
        ref={dialog}
        role="dialog"
        aria-modal="true"
        aria-labelledby="new-session-title"
        className="anim-rise mx-auto w-full max-w-[580px] border border-fg bg-canvas"
      >
        <div className="flex items-start justify-between gap-4 px-6 pt-6">
          <div>
            <h2 id="new-session-title" className="font-serif text-[28px] leading-tight tracking-[-0.01em]">
              New session
            </h2>
            <p className="mt-1 text-[14px] text-fg-2">
              Pick an agent, then describe what it should do.
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close"
            className="-mr-2 grid size-9 shrink-0 place-items-center text-fg-2 hover:bg-raised hover:text-fg"
          >
            <X size={18} />
          </button>
        </div>

        <form
          onSubmit={submit}
          onKeyDown={(e) => {
            if ((e.metaKey || e.ctrlKey) && e.key === "Enter") {
              e.preventDefault();
              if (canSubmit) e.currentTarget.requestSubmit();
            }
          }}
          className="space-y-6 px-6 pb-6 pt-5"
        >
          <fieldset>
            <legend className="mb-2 text-[13px] font-medium text-fg-2">Agent</legend>

            {profilesQuery.isPending && <p className="text-[13px] text-fg-3">Loading agents…</p>}
            {profilesQuery.isError && (
              <p role="alert" className="text-[13px] text-bad">{profilesQuery.error.message}</p>
            )}

            <div role="radiogroup" aria-label="Agent" className="grid gap-px border border-line bg-line">
              {profiles.map((p) => {
                const active = selected && keyOf(p) === keyOf(selected);
                return (
                  <button
                    key={keyOf(p)}
                    type="button"
                    role="radio"
                    aria-checked={active}
                    disabled={create.isPending}
                    onClick={() => setProfileKey(keyOf(p))}
                    className={cn(
                      "flex items-start gap-3 bg-canvas px-4 py-3 text-left transition-colors hover:bg-panel",
                      active && "bg-panel"
                    )}
                  >
                    <span
                      aria-hidden="true"
                      className={cn(
                        "mt-1 grid size-4 shrink-0 place-items-center rounded-full border",
                        active ? "border-fg" : "border-line-strong"
                      )}
                    >
                      {active && <span className="size-2 rounded-full bg-fg" />}
                    </span>
                    <span className="min-w-0">
                      <span className="block text-[15px] font-medium">
                        {titleCase(p.name)}{" "}
                        <span className="font-mono text-xs font-normal text-fg-3">v{p.version}</span>
                      </span>
                      <span className="mt-0.5 block text-[13px] text-fg-2">{p.description}</span>
                    </span>
                  </button>
                );
              })}
            </div>
          </fieldset>

          <div>
            <label htmlFor="task" className="mb-2 block text-[13px] font-medium text-fg-2">
              Task
            </label>
            <textarea
              id="task"
              ref={taskField}
              value={task}
              onChange={(e) => setTask(e.target.value)}
              rows={4}
              maxLength={10000}
              required
              disabled={create.isPending}
              placeholder="What should the agent do?"
              className={field}
            />
            {selected?.name === "calculator" && (
              <div className="mt-2 flex flex-wrap gap-2">
                {EXAMPLES.map((ex) => (
                  <button
                    key={ex}
                    type="button"
                    disabled={create.isPending}
                    onClick={() => setTask(ex)}
                    className="max-w-full truncate border border-line px-2.5 py-1 text-xs text-fg-2 hover:border-fg hover:text-fg disabled:opacity-50"
                  >
                    {ex}
                  </button>
                ))}
              </div>
            )}
          </div>

          <details className="group border-t border-line pt-4">
            <summary className="flex cursor-pointer items-baseline justify-between gap-3 text-[13px] font-medium text-fg-2 hover:text-fg">
              <span>Limits and instructions</span>
              <span className="font-normal text-fg-3">
                Up to {maxSteps} steps{instructions.trim() ? ", custom instructions" : ", default instructions"}
              </span>
            </summary>

            <div className="mt-4 space-y-5">
              <div>
                <p className="mb-1 text-[13px] text-fg-2">Step limit</p>
                <p className="mb-2 text-xs text-fg-3">
                  A step is one model reply plus any tool it calls. The session stops at the limit.
                </p>
                <Segmented
                  label="Maximum number of steps"
                  options={STEP_OPTIONS}
                  value={maxSteps}
                  onChange={setMaxSteps}
                />
              </div>

              <div>
                <label htmlFor="instructions" className="mb-2 block text-[13px] text-fg-2">
                  Instructions
                </label>
                <textarea
                  id="instructions"
                  value={instructions}
                  onChange={(e) => setInstructions(e.target.value)}
                  rows={3}
                  maxLength={5000}
                  disabled={create.isPending}
                  placeholder={selected?.default_instructions ?? "Uses the agent's defaults"}
                  className={field}
                />
                <p className="mt-1.5 text-xs text-fg-3">Leave empty to use the agent’s defaults.</p>
              </div>
            </div>
          </details>

          {create.isError && (
            <p role="alert" className="border-l-2 border-bad pl-3 text-[13px] text-bad">
              {create.error.message}
            </p>
          )}

          <div className="flex items-center justify-between gap-3">
            <p className="hidden text-xs text-fg-3 sm:block">Ctrl or ⌘ + Enter to start</p>
            <div className="ml-auto flex gap-2">
              <Button variant="ghost" onClick={onClose}>Cancel</Button>
              <Button type="submit" variant="primary" disabled={!canSubmit}>
                {create.isPending && <LoaderCircle size={15} className="animate-spin" />}
                {create.isPending ? "Starting…" : "Start session"}
              </Button>
            </div>
          </div>
        </form>
      </div>
    </div>
  );
}