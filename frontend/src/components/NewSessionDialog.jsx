import { useRef, useState } from "react";
import { LoaderCircle, X } from "lucide-react";

import { Button, CopyButton, Segmented } from "./ui";
import { useCreateSession } from "../hooks/useRuntime";
import { useDialog } from "../hooks/useDialog";

const EXAMPLES = [
  "Calculate the sum of the integers from 0 to 500.",
  "Write and run a script that lists every prime below 200.",
  "Compute the 40th Fibonacci number and verify it a second way.",
];

const STEP_OPTIONS = [3, 5, 8, 10].map((n) => ({ value: n, label: String(n) }));

const field =
  "w-full rounded-lg border border-line bg-sunken px-3 py-2.5 text-[14px] text-fg placeholder:text-fg-3 outline-none transition-colors focus:border-run disabled:opacity-60";

export default function NewSessionDialog({ onClose, onOpenSession }) {
  const dialog = useRef(null);
  const taskField = useRef(null);
  useDialog(dialog, onClose, taskField);

  const [task, setTask] = useState("");
  const [instructions, setInstructions] = useState(
    "Use available tools when needed."
  );
  const [maxSteps, setMaxSteps] = useState(5);

  const create = useCreateSession();
  const canSubmit = task.trim() && instructions.trim() && !create.isPending;

  function submit(event) {
    event.preventDefault();
    if (!canSubmit) return;

    create.mutate({
      task: task.trim(),
      instructions: instructions.trim(),
      max_steps: maxSteps,
    });
  }

  return (
    <div
      className="anim-fade fixed inset-0 z-50 overflow-y-auto bg-black/60 p-4 sm:pt-[10vh]"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
    >
      <div
        ref={dialog}
        role="dialog"
        aria-modal="true"
        aria-labelledby="new-session-title"
        className="anim-rise mx-auto w-full max-w-[560px] rounded-xl border border-line-strong bg-panel"
      >
        <div className="flex items-start justify-between gap-4 px-6 pb-2 pt-5">
          <div>
            <h2 id="new-session-title" className="text-[18px] font-semibold tracking-[-0.01em]">
              New session
            </h2>
            <p className="mt-0.5 text-[13px] text-fg-2">
              Describe the task. A worker picks it up and runs it with the sandbox tools.
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close"
            className="-mr-2 grid size-8 shrink-0 place-items-center rounded-lg text-fg-2 hover:bg-raised hover:text-fg"
          >
            <X size={18} />
          </button>
        </div>

        {create.isSuccess ? (
          <div className="px-6 pb-6 pt-4">
            <p className="text-[15px] font-medium text-ok">Session started</p>

            <p className="mt-3 flex items-center gap-1 font-mono text-xs text-fg-2">
              <span className="break-all">{create.data.session_id}</span>
              <CopyButton text={create.data.session_id} label="Copy session ID" />
            </p>

            {create.data.dispatch_status && (
              <p className="mt-1 text-[13px] text-fg-3">
                Dispatch status: {create.data.dispatch_status}
              </p>
            )}

            <div className="mt-6 flex gap-2">
              <Button
                variant="primary"
                onClick={() => onOpenSession(create.data.session_id)}
              >
                Open session
              </Button>
              <Button variant="ghost" onClick={onClose}>
                Close
              </Button>
            </div>
          </div>
        ) : (
          <form
            onSubmit={submit}
            onKeyDown={(event) => {
              if ((event.metaKey || event.ctrlKey) && event.key === "Enter") {
                event.currentTarget.requestSubmit();
              }
            }}
            className="space-y-5 px-6 pb-6 pt-4"
          >
            <div>
              <label htmlFor="task" className="mb-1.5 block text-[13px] text-fg-2">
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

              <div className="mt-2 flex flex-wrap gap-2">
                {EXAMPLES.map((example) => (
                  <button
                    key={example}
                    type="button"
                    onClick={() => setTask(example)}
                    className="max-w-full truncate rounded-md border border-line px-2.5 py-1 text-xs text-fg-2 transition-colors hover:border-line-strong hover:text-fg"
                  >
                    {example}
                  </button>
                ))}
              </div>
            </div>

            <div>
              <label htmlFor="instructions" className="mb-1.5 block text-[13px] text-fg-2">
                Instructions
              </label>
              <textarea
                id="instructions"
                value={instructions}
                onChange={(e) => setInstructions(e.target.value)}
                rows={2}
                maxLength={5000}
                required
                disabled={create.isPending}
                className={field}
              />
            </div>

            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <p className="mb-1.5 text-[13px] text-fg-2">Step limit</p>
                <Segmented
                  label="Maximum number of steps"
                  options={STEP_OPTIONS}
                  value={maxSteps}
                  onChange={setMaxSteps}
                />
              </div>
            </div>

            {create.isError && (
              <p role="alert" className="text-[13px] text-bad">
                {create.error.message}
              </p>
            )}

            <div className="flex items-center justify-between gap-3 pt-1">
              <p className="hidden text-xs text-fg-3 sm:block">Ctrl or ⌘ + Enter to start</p>
              <div className="ml-auto flex gap-2">
                <Button variant="ghost" onClick={onClose}>
                  Cancel
                </Button>
                <Button type="submit" variant="primary" disabled={!canSubmit}>
                  {create.isPending && <LoaderCircle size={15} className="animate-spin" />}
                  {create.isPending ? "Starting…" : "Start session"}
                </Button>
              </div>
            </div>
          </form>
        )}
      </div>
    </div>
  );
}
