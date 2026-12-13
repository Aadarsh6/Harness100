
import { useState } from "react";
import {
  ChevronLeft,
  ChevronRight,
} from "lucide-react";

import { useSessions } from "../hooks/useRuntime";

const PAGE_SIZE = 10;

const statuses = [
  "all",
  "queued",
  "running",
  "completed",
  "failed",
  "cancelled",
];

const statusColors = {
  queued: "text-amber-400",
  running: "text-blue-400",
  completed: "text-emerald-400",
  failed: "text-red-400",
  cancelled: "text-zinc-500",
};

export default function SessionsTable({
  selectedSessionId,
  onSelect,
}) {
  const [status, setStatus] = useState("all");

  const [cursorHistory, setCursorHistory] =
    useState([null]);

  const cursor =
    cursorHistory[cursorHistory.length - 1];

  const params = {
    limit: PAGE_SIZE,

    ...(status !== "all" && { status }),

    ...(cursor && {
      before_created_at: cursor.created_at,
      before_session_id: cursor.session_id,
    }),
  };

  const query = useSessions(params);

  const sessions = query.data?.items ?? [];

  function changeStatus(value) {
    setStatus(value);
    setCursorHistory([null]);
  }

  function nextPage() {
    if (!query.data?.next_cursor) return;

    setCursorHistory((history) => [
      ...history,
      query.data.next_cursor,
    ]);
  }

  function previousPage() {
    setCursorHistory((history) =>
      history.length > 1
        ? history.slice(0, -1)
        : history
    );
  }

  return (
    <section className="mt-10">

      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">

        <h2 className="text-xl font-medium">
          Agent sessions
        </h2>

        <select
          aria-label="Filter sessions by status"
          value={status}
          onChange={(e) =>
            changeStatus(e.target.value)
          }
          className="rounded-lg border border-zinc-800 bg-zinc-900 px-4 py-2 text-sm"
        >
          {statuses.map((value) => (
            <option key={value} value={value}>
              {value.charAt(0).toUpperCase() +
                value.slice(1)}
            </option>
          ))}
        </select>

      </div>

      {query.isPending && (
        <p className="p-5 text-sm text-zinc-500">
          Loading sessions...
        </p>
      )}

      {query.isError && (
        <p className="mb-4 text-sm text-red-400">
          {query.error.message}
        </p>
      )}

      <div className="overflow-x-auto rounded-xl border border-zinc-800">

        <table className="w-full text-left text-sm">

          <thead className="bg-zinc-900 text-zinc-400">
            <tr>
              <th className="p-4">Task</th>
              <th className="p-4">Provider</th>
              <th className="p-4">Status</th>
              <th className="p-4">Steps</th>
            </tr>
          </thead>

          <tbody>
            {sessions.map((session) => (
              <tr
                key={session.session_id}
                className={`border-t border-zinc-800 hover:bg-zinc-900/60 ${
                  selectedSessionId === session.session_id
                    ? "bg-zinc-900"
                    : ""
                }`}
              >
                <td className="p-4">
                  <button
                    onClick={() =>
                      onSelect(session.session_id)
                    }
                    aria-expanded={
                      selectedSessionId ===
                      session.session_id
                    }
                    className="text-left hover:text-lime-400 hover:underline"
                  >
                    {session.task}
                  </button>
                </td>

                <td className="p-4 text-zinc-400">
                  {session.provider_name ??
                    "Unassigned"}
                </td>

                <td className="p-4">
                  <span
                    className={
                      statusColors[session.status] ??
                      "text-zinc-400"
                    }
                  >
                    ● {session.status}
                  </span>
                </td>

                <td className="p-4 tabular-nums">
                  {session.completed_steps}/
                  {session.max_steps}
                </td>

              </tr>
            ))}
          </tbody>

        </table>

        {query.isSuccess &&
          sessions.length === 0 && (
            <p className="p-8 text-center text-sm text-zinc-500">
              No matching sessions.
            </p>
          )}

      </div>

      <div className="mt-4 flex items-center justify-between">

        <p className="text-sm text-zinc-500">
          Page {cursorHistory.length} ·{" "}
          {sessions.length} sessions
        </p>

        <div className="flex gap-2">

          <button
            onClick={previousPage}
            disabled={cursorHistory.length === 1}
            className="flex items-center gap-1 rounded-lg border border-zinc-800 px-3 py-2 text-sm disabled:opacity-30"
          >
            <ChevronLeft size={16} />
            Previous
          </button>

          <button
            onClick={nextPage}
            disabled={
              !query.data?.has_more ||
              query.isFetching
            }
            className="flex items-center gap-1 rounded-lg border border-zinc-800 px-3 py-2 text-sm disabled:opacity-30"
          >
            Next
            <ChevronRight size={16} />
          </button>

        </div>
      </div>

    </section>
  );
}
