import { useRef, useState } from "react";
import { LoaderCircle, X } from "lucide-react";

import { Button, CopyButton, Segmented } from "./ui";
import { useCreateSession, useProfiles } from "../hooks/useRuntime";
import { useDialog } from "../hooks/useDialog";

const EXAMPLES = [
  "Calculate the sum of integers from 0 to 500.",
  "Calculate the sum of integers from 0 to 1000.",
  "Calculate the sum of integers from 0 to 2500.",
];

const STEP_OPTIONS = [3, 5, 8, 10].map((n) => ({
  value: n,
  label: String(n),
}));

const field =
  "w-full rounded-lg border border-line bg-sunken px-3 py-2.5 text-[14px] text-fg placeholder:text-fg-3 outline-none transition-colors focus:border-run disabled:opacity-60";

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

  const selectedProfile = profileKey
    ? profiles.find(
        (profile) =>
          `${profile.name}:${profile.version}` === profileKey
      )
    : profiles[0];

  const create = useCreateSession();

  const canSubmit =
    Boolean(task.trim()) &&
    Boolean(selectedProfile) &&
    !profilesQuery.isError &&
    !create.isPending;

  function submit(event) {
    event.preventDefault();

    if (!canSubmit) return;

    create.mutate({
      task: task.trim(),
      instructions: instructions.trim() || null,
      agent_type: selectedProfile.name,
      agent_version: selectedProfile.version,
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
        {/* Dialog header */}

        <div className="flex items-start justify-between gap-4 px-6 pb-2 pt-5">
          <div>
            <h2
              id="new-session-title"
              className="text-[18px] font-semibold tracking-[-0.01em]"
            >
              New session
            </h2>

            <p className="mt-0.5 text-[13px] text-fg-2">
              Describe the task. A worker executes it using the
              selected agent profile and its available tools.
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
          /* Successful submission */

          <div className="px-6 pb-6 pt-4">
            <p className="text-[15px] font-medium text-ok">
              Session submitted
            </p>

            <p className="mt-3 flex items-center gap-1 font-mono text-xs text-fg-2">
              <span className="break-all">
                {create.data.session_id}
              </span>

              <CopyButton
                text={create.data.session_id}
                label="Copy session ID"
              />
            </p>

            {create.data.dispatch_status && (
              <p className="mt-1 text-[13px] text-fg-3">
                Dispatch status: {create.data.dispatch_status}
              </p>
            )}

            <div className="mt-6 flex gap-2">
              <Button
                variant="primary"
                onClick={() =>
                  onOpenSession(create.data.session_id)
                }
              >
                Open session
              </Button>

              <Button variant="ghost" onClick={onClose}>
                Close
              </Button>
            </div>
          </div>
        ) : (
          /* Session creation form */

          <form
            onSubmit={submit}
            onKeyDown={(event) => {
              if (
                (event.metaKey || event.ctrlKey) &&
                event.key === "Enter"
              ) {
                event.preventDefault();

                if (canSubmit) {
                  event.currentTarget.requestSubmit();
                }
              }
            }}
            className="space-y-5 px-6 pb-6 pt-4"
          >
            {/* Agent profile */}

            <div>
              <label
                htmlFor="agent-profile"
                className="mb-1.5 block text-[13px] text-fg-2"
              >
                Agent profile
              </label>

              <select
                id="agent-profile"
                value={
                  selectedProfile
                    ? `${selectedProfile.name}:${selectedProfile.version}`
                    : ""
                }
                onChange={(event) =>
                  setProfileKey(event.target.value)
                }
                disabled={
                  profilesQuery.isPending ||
                  profilesQuery.isError ||
                  create.isPending ||
                  profiles.length === 0
                }
                className={field}
              >
                {!selectedProfile && (
                  <option value="">
                    {profilesQuery.isPending
                      ? "Loading profiles..."
                      : "No profile selected"}
                  </option>
                )}

                {profiles.map((profile) => (
                  <option
                    key={`${profile.name}:${profile.version}`}
                    value={`${profile.name}:${profile.version}`}
                  >
                    {profile.name} · v{profile.version}
                  </option>
                ))}
              </select>

              {selectedProfile && (
                <p className="mt-2 text-xs text-fg-3">
                  {selectedProfile.description}
                </p>
              )}

              {profilesQuery.isError && (
                <p
                  role="alert"
                  className="mt-2 text-xs text-bad"
                >
                  {profilesQuery.error.message}
                </p>
              )}
            </div>

            {/* Task */}

            <div>
              <label
                htmlFor="task"
                className="mb-1.5 block text-[13px] text-fg-2"
              >
                Task
              </label>

              <textarea
                id="task"
                ref={taskField}
                value={task}
                onChange={(event) =>
                  setTask(event.target.value)
                }
                rows={4}
                maxLength={10000}
                required
                disabled={create.isPending}
                placeholder="What should the agent do?"
                className={field}
              />

              {selectedProfile?.name === "calculator" && (
                <div className="mt-2 flex flex-wrap gap-2">
                  {EXAMPLES.map((example) => (
                    <button
                      key={example}
                      type="button"
                      disabled={create.isPending}
                      onClick={() => setTask(example)}
                      className="max-w-full truncate rounded-md border border-line px-2.5 py-1 text-xs text-fg-2 transition-colors hover:border-line-strong hover:text-fg disabled:opacity-50"
                    >
                      {example}
                    </button>
                  ))}
                </div>
              )}
            </div>

            {/* Optional instructions */}

            <div>
              <label
                htmlFor="instructions"
                className="mb-1.5 block text-[13px] text-fg-2"
              >
                Instructions (optional)
              </label>

              <textarea
                id="instructions"
                value={instructions}
                onChange={(event) =>
                  setInstructions(event.target.value)
                }
                rows={3}
                maxLength={5000}
                disabled={create.isPending}
                placeholder={
                  selectedProfile?.default_instructions ??
                  "Select an agent profile"
                }
                className={field}
              />

              <p className="mt-1.5 text-xs text-fg-3">
                Leave empty to use the agent's default instructions.
              </p>
            </div>

            {/* Execution budget */}

            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <p className="mb-1.5 text-[13px] text-fg-2">
                  Step limit
                </p>

                <Segmented
                  label="Maximum number of steps"
                  options={STEP_OPTIONS}
                  value={maxSteps}
                  onChange={setMaxSteps}
                />
              </div>
            </div>

            {/* Submission error */}

            {create.isError && (
              <p role="alert" className="text-[13px] text-bad">
                {create.error.message}
              </p>
            )}

            {/* Form actions */}

            <div className="flex items-center justify-between gap-3 pt-1">
              <p className="hidden text-xs text-fg-3 sm:block">
                Ctrl or ⌘ + Enter to start
              </p>

              <div className="ml-auto flex gap-2">
                <Button
                  type="button"
                  variant="ghost"
                  onClick={onClose}
                >
                  Cancel
                </Button>

                <Button
                  type="submit"
                  variant="primary"
                  disabled={!canSubmit}
                >
                  {create.isPending && (
                    <LoaderCircle
                      size={15}
                      className="animate-spin"
                    />
                  )}

                  {create.isPending
                    ? "Starting…"
                    : "Start session"}
                </Button>
              </div>
            </div>
          </form>
        )}
      </div>
    </div>
  );
}