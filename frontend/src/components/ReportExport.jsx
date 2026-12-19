import { useState } from "react";
import { createPortal } from "react-dom";

import {
  Download,
  FileText,
  Copy,
} from "lucide-react";

import { Button } from "./ui";
import ResearchReport from "./ResearchReport";

import "./report-print.css";

function buildMarkdown(session, content) {
  const validation = session.result?.citation_validation;

  return [
    content,
    "",
    "---",
    "",
    "## Harness100 execution metadata",
    "",
    `- Session ID: ${session.session_id}`,
    `- Agent: Research v${session.agent_version}`,
    `- Provider: ${session.provider_name ?? "Unknown"}`,
    `- Outcome: ${session.result?.status ?? session.status}`,
    `- Completed steps: ${session.completed_steps}`,
    `- Citation validation: ${validation?.status ?? "Not available"}`,
    `- Matched citations: ${validation?.matched_count ?? "N/A"}`,
    `- Unknown citations: ${validation?.unknown_count ?? "N/A"}`,
    "",
    "> Citation validation checks source provenance, not the independent accuracy of every claim.",
    "",
  ].join("\n");
}

export default function ReportExport({ session, content }) {
  const [feedback, setFeedback] = useState("");

  const markdown = buildMarkdown(session, content);

  function downloadMarkdown() {
    setFeedback("");

    const blob = new Blob(
      [markdown],
      { type: "text/markdown;charset=utf-8" }
    );

    const url = URL.createObjectURL(blob);

    const link = document.createElement("a");

    link.href = url;
    link.download = `harness100-research-${session.session_id}.md`;

    document.body.appendChild(link);
    link.click();
    link.remove();

    window.setTimeout(() => {
      URL.revokeObjectURL(url);
    }, 1000);

    setFeedback("Markdown download requested.");
  }

  async function copyReport() {
    try {
      await navigator.clipboard.writeText(markdown);
      setFeedback("Report copied.");
    } catch {
      setFeedback(
        "Clipboard access failed. Download Markdown instead."
      );
    }
  }

  function printReport() {
    setFeedback("");
    window.print();
  }

  return (
    <>
      <div className="mt-4">
        <div className="flex flex-wrap items-center gap-2">

          <Button onClick={downloadMarkdown}>
            <Download size={14} />
            Markdown
          </Button>

          <Button onClick={printReport}>
            <FileText size={14} />
            Print / PDF
          </Button>

          <Button variant="ghost" onClick={copyReport}>
            <Copy size={14} />
            Copy report
          </Button>

        </div>

        {feedback && (
          <p
            role="status"
            className="mt-2 text-xs text-fg-2"
          >
            {feedback}
          </p>
        )}
      </div>

      {createPortal(
        <article className="research-print-root">
          <ResearchReport content={markdown} />
        </article>,
        document.body
      )}
    </>
  );
}