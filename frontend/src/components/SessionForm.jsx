
import { useState } from "react";
import { Plus, LoaderCircle } from "lucide-react";

import { useCreateSession } from "../hooks/useRuntime";

export default function SessionForm() {
  const [task, setTask] = useState("");
  const [instructions, setInstructions] = useState(
    "Use available tools when needed."
  );

  const createSession = useCreateSession();

  function handleSubmit(event) {
    event.preventDefault();

    if (!task.trim() || createSession.isPending) return;

    createSession.mutate(
      {
        task: task.trim(),
        instructions: instructions.trim(),
        max_steps: 5,
      },
      {
        onSuccess: () => {
          setTask("");
        },
      }
    );
  }

  return (
    <section className="mt-8 rounded-xl border border-zinc-800 bg-zinc-900/40 p-6">

      <h2 className="text-lg font-semibold">
        Submit agent session
      </h2>

      <p className="mt-1 text-sm text-zinc-500">
        Dispatch a new task to the execution runtime.
      </p>

      <form
        onSubmit={handleSubmit}
        className="mt-5 space-y-4"
      >
        <div>
          <label
            htmlFor="task"
            className="mb-2 block text-sm text-zinc-400"
          >
            Task
          </label>

          <textarea
            id="task"
            value={task}
            onChange={(e) => setTask(e.target.value)}
            placeholder="Calculate the sum of integers from 0 to 500..."
            rows={3}
            required
            maxLength={10000}
            disabled={createSession.isPending}
            className="w-full rounded-lg border border-zinc-800 bg-zinc-950 p-3 text-sm outline-none focus:border-lime-500"
          />
        </div>

        <div>
          <label
            htmlFor="instructions"
            className="mb-2 block text-sm text-zinc-400"
          >
            Instructions
          </label>

          <textarea
            id="instructions"
            value={instructions}
            onChange={(e) =>
              setInstructions(e.target.value)
            }
            rows={2}
            required
            maxLength={5000}
            disabled={createSession.isPending}
            className="w-full rounded-lg border border-zinc-800 bg-zinc-950 p-3 text-sm outline-none focus:border-lime-500"
          />
        </div>

        <button
          type="submit"
          disabled={
            createSession.isPending ||
            !task.trim() ||
            !instructions.trim()
          }
          className="flex items-center gap-2 rounded-lg bg-lime-400 px-5 py-2.5 text-sm font-semibold text-zinc-950 hover:bg-lime-300 disabled:opacity-50"
        >
          {createSession.isPending ? (
            <LoaderCircle
              size={16}
              className="animate-spin"
            />
          ) : (
            <Plus size={16} />
          )}

          {createSession.isPending
            ? "Submitting..."
            : "Launch session"}
        </button>
      </form>

      {createSession.isError && (
        <p className="mt-4 text-sm text-red-400">
          {createSession.error.message}
        </p>
      )}

      {createSession.isSuccess && (
        <div className="mt-4 rounded-lg border border-emerald-900 bg-emerald-950/30 p-3">
          <p className="text-sm text-emerald-400">
            Session accepted successfully.
          </p>

          <p className="mt-1 break-all font-mono text-xs text-zinc-400">
            {createSession.data.session_id}
          </p>

          <p className="mt-1 text-xs text-zinc-400">
            Dispatch: {createSession.data.dispatch_status}
          </p>
        </div>
      )}

    </section>
  );
}
