import argparse
import json
import re

from pathlib import Path

from research.citations import validate_citations


REFERENCE_HEADING = re.compile(
    r"^#{1,6}\s+(?:\d+[.)]\s*)?"
    r"(?:\*{1,2})?"
    r"(?:source links|sources|references|"
    r"bibliography|further reading|"
    r"harness100 execution metadata)\b",
    re.IGNORECASE
)


def extract_report_body(output):

    lines = []

    for line in output.splitlines():

        if REFERENCE_HEADING.match(line.strip()):

            break

        lines.append(line)

    return "\n".join(lines)


def evaluate_session(session):

    if session.get("agent_type") != "research":

        raise ValueError("Expected a research session")

    result = session.get("result") or {}

    output = result.get("output")

    if not isinstance(output, str):

        output = ""

    messages = session.get("messages") or []

    citations = validate_citations(
        output,
        messages
    )

    body_citations = validate_citations(
        extract_report_body(output),
        messages
    )

    checks = {
        "session_completed": (
            session.get("status") == "completed"
        ),

        "successful_outcome": (
            result.get("status")
            in ("finished", "verified")
        ),

        "report_present": bool(output.strip()),

        "citation_provenance": citations["valid"]
    }

    warnings = []

    if citations["retrieved_count"] == 0:

        warnings.append(
            "No usable sources were retrieved."
        )

    if citations["unknown_count"] > 0:

        warnings.append(
            "The report contains unrecognized source URLs."
        )

    if (
        citations["matched_count"] > 0
        and body_citations["matched_count"] == 0
    ):

        warnings.append(
            "Sources are listed, but no matched URL "
            "was detected within the report body."
        )

    return {
        "session_id": session.get("session_id"),

        "agent_version": session.get("agent_version"),

        "provider": session.get("provider_name"),

        "checks": checks,

        "integrity_passed": all(checks.values()),

        "retrieved_sources": citations["retrieved_count"],

        "matched_citations": citations["matched_count"],

        "unknown_citations": citations["unknown_count"],

        "in_body_matched_citations": (
            body_citations["matched_count"]
        ),

        "citation_status": citations["status"],

        "warnings": warnings,

        "claim_accuracy": "requires_evidence_review"
    }


def main():

    parser = argparse.ArgumentParser(
        description="Evaluate a Harness100 research session"
    )

    parser.add_argument(
        "session_file",
        type=Path
    )

    args = parser.parse_args()

    session = json.loads(
        args.session_file.read_text(encoding="utf-8")
    )

    evaluation = evaluate_session(session)

    print(json.dumps(
        evaluation,
        indent=4,
        ensure_ascii=False
    ))


if __name__ == "__main__":

    main()