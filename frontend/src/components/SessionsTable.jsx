import { useState } from "react";
import { ChevronLeft, ChevronRight } from "lucide-react";

import { Button, Meter, Panel, Segmented, StatusBadge } from "./ui";
import { useSessions } from "../hooks/useRuntime";
import { useNow } from "../hooks/useNow";
import { cn, shortId, timeAgo, titleCase } from "../lib/format";
import { STATUS } from "../lib/status";

const FILTERS = [
  { value: "all", label: "All" },
  { value: "running", label: "Running" },
  { value: "queued", label: "Queued" },
  { value: "completed", label: "Completed" },
  { value: "failed", label: "Failed" },
  { value: "cancelled", label: "Cancelled" },
];

const th = "py-2.5 px-4 text-left text-xs font-normal text-fg-3";

export default function SessionsTable({
  selectedId,
  onSelect,
  onNew,
  compact = false,
}) {
  const pageSize = compact ? 6 : 12;

  const [status, setStatus] = useState("all");
  const [cursors, setCursors] = useState([null]);
  const cursor = cursors[cursors.length - 1];

  const now = useNow(10000);

  const query = useSessions({
    limit: pageSize,
    ...(status !== "all" && { status }),
    ...(cursor && {
      before_created_at: cursor.created_at,
      before_session_id: cursor.session_id,
    }),
  });

  const rows = query.data?.items ?? [];

  function changeStatus(value) {
    setStatus(value);
    setCursors([null]);
  }

  function next() {
    const nextCursor = query.data?.next_cursor;
    if (nextCursor) setCursors((history) => [...history, nextCursor]);
  }

  function previous() {
    setCursors((history) => (history.length > 1 ? history.slice(0, -1) : history));
  }

  return (
    <div>
      {!compact && (
        <div className="mb-4 overflow-x-auto">
          <Segmented
            label="Filter sessions by status"
            options={FILTERS}
            value={status}
            onChange={changeStatus}
          />
        </div>
      )}

      {query.isError && (
        <p role="alert" className="mb-3 text-[13px] text-bad">
          {query.error.message}
        </p>
      )}

      <Panel className="overflow-hidden">
        <div
          className={cn(
            "overflow-x-auto transition-opacity",
            query.isPlaceholderData && "opacity-60"
          )}
        >
          <table className="w-full min-w-[760px] text-[14px]">
            <thead>
              <tr>
                <th className={cn(th, "pl-5")}>Task</th>
                <th className={th}>Status</th>
                <th className={th}>Provider</th>
                <th className={th}>Progress</th>
                <th className={cn(th, "pr-5")}>Started</th>
              </tr>
            </thead>

            <tbody>
              {rows.map((session) => {
                const selected = selectedId === session.session_id;
                const tone = STATUS[session.status]?.tone ?? "idle";

                return (
                  <tr
                    key={session.session_id}
                    onClick={() => onSelect(session.session_id)}
                    className={cn(
                      "cursor-pointer border-t border-line transition-colors hover:bg-raised/50",
                      selected && "bg-raised/70"
                    )}
                  >
                    <td
                      className={cn(
                        "py-3 pl-5 pr-4",
                        selected && "shadow-[inset_2px_0_0_var(--color-run)]"
                      )}
                    >
                      <button
                        type="button"
                        onClick={(event) => {
                          event.stopPropagation();
                          onSelect(session.session_id);
                        }}
                        className="block max-w-[46ch] truncate text-left hover:text-white"
                      >
                        {session.task}
                      </button>
                      <span className="mt-0.5 block font-mono text-xs text-fg-3">
                        {shortId(session.session_id)}
                      </span>
                    </td>

                    <td className="px-4">
                      <StatusBadge status={session.status} />
                    </td>

                    <td className="px-4 text-fg-2">
                      {session.provider_name
                        ? titleCase(session.provider_name)
                        : <span className="text-fg-3">Not assigned</span>}
                    </td>

                    <td className="px-4">
                      <div className="flex items-center gap-3">
                        <Meter
                          value={session.completed_steps}
                          max={session.max_steps}
                          tone={tone}
                          className="w-16"
                        />
                        <span className="text-[13px] tabular-nums text-fg-2">
                          {session.completed_steps}/{session.max_steps}
                        </span>
                      </div>
                    </td>

                    <td
                      className="whitespace-nowrap py-3 pl-4 pr-5 text-fg-2"
                      title={new Date(session.created_at).toLocaleString()}
                    >
                      {timeAgo(session.created_at, now)}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>

        {query.isPending && (
          <p className="px-6 py-12 text-center text-[13px] text-fg-3">
            Loading sessions…
          </p>
        )}

        {query.isSuccess && rows.length === 0 && (
          <div className="px-6 py-14 text-center">
            <p className="text-[15px]">
              {status === "all"
                ? "No sessions yet"
                : `No ${status} sessions`}
            </p>
            <p className="mt-1 text-[13px] text-fg-2">
              {status === "all"
                ? "Start one and it will show up here."
                : "Try another filter, or start a new session."}
            </p>
            <Button variant="primary" className="mt-5" onClick={onNew}>
              New session
            </Button>
          </div>
        )}
      </Panel>

      {!compact && rows.length > 0 && (
        <div className="mt-4 flex items-center justify-between">
          <p className="text-[13px] text-fg-3">
            Page {cursors.length}, showing {rows.length}{" "}
            {rows.length === 1 ? "session" : "sessions"}
          </p>

          <div className="flex gap-2">
            <Button onClick={previous} disabled={cursors.length === 1}>
              <ChevronLeft size={15} />
              Previous
            </Button>
            <Button
              onClick={next}
              disabled={!query.data?.has_more || query.isFetching}
            >
              Next
              <ChevronRight size={15} />
            </Button>
          </div>
        </div>
      )}
    </div>
  );
}
