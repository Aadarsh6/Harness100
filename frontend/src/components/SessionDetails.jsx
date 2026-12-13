import {
  X,
  Bot,
  Container,
  CheckCircle2,
  Clock,
  Terminal,
} from "lucide-react";

import {
  useSession,
  useCancelSession,
} from "../hooks/useRuntime";


function parseJSON(value) {
  try {
    return JSON.parse(value);
  } catch {
    return value;
  }
}


function DataBlock({ value }) {
  const parsed = parseJSON(value);

  return (
    <pre className="mt-2 overflow-x-auto whitespace-pre-wrap break-all rounded-lg border border-zinc-800 bg-zinc-950 p-4 font-mono text-xs text-zinc-300">
      {typeof parsed === "string"
        ? parsed
        : JSON.stringify(parsed, null, 2)}
    </pre>
  );
}


function TimelineItem({ icon: Icon, title, children }) {
  return (
    <div className="relative border-l border-zinc-800 pb-8 pl-7 last:pb-2">

      <div className="absolute -left-3 top-0 flex h-6 w-6 items-center justify-center rounded-full border border-zinc-700 bg-zinc-900">
        <Icon size={13} className="text-lime-400" />
      </div>

      <h4 className="text-sm font-medium">
        {title}
      </h4>

      <div className="mt-2 text-sm text-zinc-400">
        {children}
      </div>

    </div>
  );
}


function ExecutionTimeline({ messages }) {

  return (
    <div className="ml-3 mt-6">

      {messages.map((message, index) => {

        if (message.role === "assistant") {

          const step = messages
            .slice(0, index + 1)
            .filter((item) => item.role === "assistant")
            .length;

          return (
            <TimelineItem
              key={index}
              icon={Bot}
              title={`Step ${step} — LLM response`}
            >

              {message.content && (
                <DataBlock value={message.content} />
              )}

              {message.tool_calls?.map((call) => (
                <div
                  key={call.id}
                  className="mt-3 rounded-lg border border-zinc-800 bg-zinc-900/50 p-4"
                >
                  <p className="text-xs text-zinc-500">
                    Tool requested
                  </p>

                  <p className="mt-1 font-mono text-lime-400">
                    {call.function?.name}
                  </p>

                  <DataBlock
                    value={call.function?.arguments}
                  />

                  <p className="mt-2 break-all font-mono text-xs text-zinc-500">
                    Call ID: {call.id}
                  </p>

                </div>
              ))}

            </TimelineItem>
          );
        }


        if (message.role === "tool") {

          const result = parseJSON(message.content);

          const isSandboxResult =
            result &&
            typeof result === "object" &&
            "container_name" in result;

          return (
            <TimelineItem
              key={index}
              icon={isSandboxResult ? Container : Terminal}
              title={
                isSandboxResult
                  ? "Docker sandbox result"
                  : "Tool response"
              }
            >

              {isSandboxResult && (
                <div className="grid gap-3 sm:grid-cols-2">

                  <div>
                    <p className="text-xs text-zinc-500">
                      Execution status
                    </p>

                    <p className={
                      result.status === "success"
                        ? "mt-1 text-emerald-400"
                        : "mt-1 text-red-400"
                    }>
                      {result.status}
                    </p>
                  </div>

                  <div>
                    <p className="text-xs text-zinc-500">
                      Exit code
                    </p>

                    <p className="mt-1">
                      {result.exit_code ?? "N/A"}
                    </p>
                  </div>

                  <div className="sm:col-span-2">
                    <p className="text-xs text-zinc-500">
                      Standard output
                    </p>

                    <DataBlock
                      value={result.stdout || "(empty)"}
                    />
                  </div>

                  {result.stderr && (
                    <div className="sm:col-span-2">
                      <p className="text-xs text-red-400">
                        Standard error
                      </p>

                      <DataBlock value={result.stderr} />
                    </div>
                  )}

                </div>
              )}

              <details className="mt-3">
                <summary className="cursor-pointer text-xs text-zinc-500">
                  View raw tool response
                </summary>

                <DataBlock value={message.content} />
              </details>

              <p className="mt-2 break-all font-mono text-xs text-zinc-500">
                Call ID: {message.tool_call_id}
              </p>

            </TimelineItem>
          );
        }

        return null;
      })}

    </div>
  );
}


export default function SessionDetails({
  sessionId,
  onClose,
}) {

  const query = useSession(sessionId);

  const session = query.data;

  const cancelSession = useCancelSession();

  const canCancel = ["queued", "running"].includes(
    session?.status
  );

  function handleCancel() {
    const confirmed = window.confirm(
      "Are you sure you want to cancel this session?"
    );

    if (confirmed) {
      cancelSession.mutate(sessionId);
    }
  }

  return (
    <section className="mt-8 rounded-xl border border-zinc-800 bg-zinc-900/30 p-6">

      <div className="flex items-center justify-between">

        <div className="flex items-center gap-2">
          <Terminal size={20} className="text-lime-400" />

          <h2 className="text-xl font-semibold">
            Session inspector
          </h2>
        </div>

        <button
          onClick={onClose}
          aria-label="Close session inspector"
          className="rounded-lg p-2 text-zinc-400 hover:bg-zinc-800"
        >
          <X size={20} />
        </button>

      </div>

      {query.isPending && (
        <p className="mt-6 text-zinc-500">
          Loading session...
        </p>
      )}

      {query.isError && (
        <p className="mt-6 text-red-400">
          {query.error.message}
        </p>
      )}

      {session && (
        <>

          <div className="mt-6">

            <span className={
              session.status === "completed"
                ? "text-sm text-emerald-400"
                : "text-sm text-zinc-400"
            }>
              ● {session.status}
            </span>

            <h3 className="mt-2 text-lg font-medium">
              {session.task}
            </h3>

            <p className="mt-2 break-all font-mono text-xs text-zinc-500">
              {session.session_id}
            </p>

          </div>

          {canCancel && (
            <button
              onClick={handleCancel}
              disabled={
                cancelSession.isPending ||
                cancelSession.isSuccess
              }
              className="mt-4 rounded-lg border border-red-900 bg-red-950/30 px-4 py-2 text-sm text-red-400 hover:bg-red-950 disabled:opacity-50"
            >
              {cancelSession.isPending
                ? "Cancelling..."
                : "Cancel execution"}
            </button>
          )}

          {cancelSession.isError && (
            <p className="mt-3 text-sm text-red-400">
              {cancelSession.error.message}
            </p>
          )}

          {cancelSession.isSuccess && (
            <p className="mt-3 text-sm text-amber-400">
              Cancellation committed. Execution cleanup may still be in progress.
            </p>
          )}

          <div className="mt-6 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">

            {[
              {
                label: "Provider",
                value: session.provider_name ?? "Unassigned",
              },
              {
                label: "Completed steps",
                value: `${session.completed_steps}/${session.max_steps}`,
              },
              {
                label: "Fencing token",
                value: session.fencing_token,
              },
              {
                label: "Database version",
                value: session.version,
              },
            ].map(({ label, value }) => (
              <div
                key={label}
                className="rounded-lg border border-zinc-800 bg-zinc-950 p-4"
              >
                <p className="text-xs text-zinc-500">
                  {label}
                </p>

                <p className="mt-2 text-xl font-semibold">
                  {value}
                </p>
              </div>
            ))}

          </div>

          <div className="mt-6 rounded-lg border border-zinc-800 p-4">
            <p className="text-xs text-zinc-500">
              Instructions
            </p>

            <p className="mt-2 whitespace-pre-wrap text-sm text-zinc-300">
              {session.instructions}
            </p>
          </div>

          <div className="mt-8">

            <h3 className="font-semibold">
              Committed execution history
            </h3>

            <div className="ml-3 mt-6">

              <TimelineItem
                icon={Clock}
                title="Session created"
              >
                {new Date(
                  session.created_at
                ).toLocaleString()}
              </TimelineItem>

            </div>

            <ExecutionTimeline
              messages={session.messages ?? []}
            />

            {session.completed_steps === 0 && (
              <p className="mt-2 text-sm text-zinc-500">
                No execution steps committed yet.
              </p>
            )}

          </div>

          {session.result && (
            <div className="mt-6 rounded-lg border border-zinc-800 bg-zinc-950 p-5">

              <div className="flex items-center gap-2">
                <CheckCircle2 size={18} />

                <h3 className="font-medium">
                  Final result
                </h3>
              </div>

              <p className="mt-2 text-sm text-zinc-400">
                Outcome: {session.result.status}
              </p>

              <DataBlock value={session.result} />

            </div>
          )}

          <p className="mt-6 text-xs text-zinc-500">
            Last database update:{" "}
            {new Date(
              session.updated_at
            ).toLocaleString()}
          </p>

        </>
      )}

    </section>
  );
}
