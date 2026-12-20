import { useState } from "react";
import { ChevronLeft, ChevronRight } from "lucide-react";

import { Button, Meter, StatusBadge } from "./ui";
import { useSessions } from "../hooks/useRuntime";
import { useNow } from "../hooks/useNow";
import { cn, shortId, timeAgo, titleCase } from "../lib/format";
import { STATUS } from "../lib/status";

const FILTERS = ["all", "running", "queued", "completed", "failed", "cancelled"];

const th = "border-t border-fg py-2.5 pr-4 text-left text-[11px] font-medium uppercase tracking-[0.09em] text-fg-3";

export default function SessionsTable({ selectedId, onSelect, onNew, compact = false }) {
  const pageSize = compact ? 6 : 12;

  const [status, setStatus] = useState("all");
  const [cursors, setCursors] = useState([null]);
  const cursor = cursors[cursors.length - 1];
  const now = useNow(10000);

  const query = useSessions({
    limit: pageSize,
    ...(status !== "all" && { status }),
    ...(cursor && { before_created_at: cursor.created_at, before_session_id: cursor.session_id }),
  });

  const rows = query.data?.items ?? [];

  function changeStatus(value) {
    setStatus(value);
    setCursors([null]);
  }
  function next() {
    const nextCursor = query.data?.next_cursor;
    if (nextCursor) setCursors((h) => [...h, nextCursor]);
  }
  function previous() {
    setCursors((h) => (h.length > 1 ? h.slice(0, -1) : h));
  }

  return (
    <div>
      {!compact && (
        <div role="tablist" aria-label="Filter sessions by status" className="mb-4 flex flex-wrap gap-1">
          {FILTERS.map((f) => (
            <button
              key={f}
              type="button"
              role="tab"
              aria-selected={f === status}
              onClick={() => changeStatus(f)}
              className={cn(
                "border px-3 py-1 text-[13px] transition-colors",
                f === status ? "border-fg text-fg" : "border-transparent text-fg-3 hover:text-fg-2"
              )}
            >
              {titleCase(f)}
            </button>
          ))}
        </div>
      )}

      {query.isError && (
        <p role="alert" className="mb-3 text-[13px] text-bad">{query.error.message}</p>
      )}

      <div className={cn("overflow-x-auto transition-opacity", query.isPlaceholderData && "opacity-60")}>
        <table className="w-full min-w-[720px] text-[14px]">
          <thead>
            <tr>
              <th className={th}>Task</th>
              <th className={th}>Status</th>
              <th className={th}>Agent</th>
              <th className={th}>Provider</th>
              <th className={th}>Progress</th>
              <th className={cn(th, "pr-0 text-right")}>Started</th>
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
                  className={cn("cursor-pointer transition-colors hover:bg-panel", selected && "bg-panel")}
                >
                  <td className="border-t border-line py-3.5 pr-4">
                    <button
                      type="button"
                      onClick={(e) => { e.stopPropagation(); onSelect(session.session_id); }}
                      className="block max-w-[46ch] truncate text-left hover:text-acc"
                    >
                      {session.task}
                    </button>
                    <span className="mt-0.5 block font-mono text-xs text-fg-3">{shortId(session.session_id)}</span>
                  </td>
                  <td className="border-t border-line pr-4"><StatusBadge status={session.status} /></td>
                  <td className="border-t border-line pr-4 text-fg-2">
                    {session.agent_type ? titleCase(session.agent_type) : <span className="text-fg-3">–</span>}
                  </td>
                  <td className="border-t border-line pr-4 text-fg-2">
                    {session.provider_name ? titleCase(session.provider_name) : <span className="text-fg-3">–</span>}
                  </td>
                  <td className="border-t border-line pr-4">
                    <div className="flex items-center gap-3">
                      <Meter value={session.completed_steps} max={session.max_steps} tone={tone} className="w-[70px]" />
                      <span className="font-mono text-xs text-fg-2">{session.completed_steps}/{session.max_steps}</span>
                    </div>
                  </td>
                  <td
                    className="whitespace-nowrap border-t border-line py-3.5 text-right text-fg-2"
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

      {query.isPending && <p className="border-t border-line py-12 text-center text-[13px] text-fg-3">Loading sessions…</p>}

      {query.isSuccess && rows.length === 0 && (
        <div className="border-t border-line py-14">
          <p className="font-serif text-[22px]">{status === "all" ? "No sessions yet" : `No ${status} sessions`}</p>
          <p className="mt-1 text-[13px] text-fg-2">
            {status === "all" ? "Start one and it will show up here." : "Try another filter, or start a new session."}
          </p>
          <Button variant="primary" className="mt-5" onClick={onNew}>New session</Button>
        </div>
      )}

      {!compact && rows.length > 0 && (
        <div className="mt-5 flex items-center justify-between border-t border-line pt-4">
          <p className="text-[13px] text-fg-3">
            Page {cursors.length}, showing {rows.length} {rows.length === 1 ? "session" : "sessions"}
          </p>
          <div className="flex gap-2">
            <Button onClick={previous} disabled={cursors.length === 1}>
              <ChevronLeft size={15} /> Previous
            </Button>
            <Button onClick={next} disabled={!query.data?.has_more || query.isFetching}>
              Next <ChevronRight size={15} />
            </Button>
          </div>
        </div>
      )}
    </div>
  );
}