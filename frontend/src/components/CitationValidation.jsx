export default function CitationValidation({ validation }) {
  if (!validation) return null;

  const passed =
    validation.status === "passed" && validation.valid === true;

  const labels = {
    passed: "Passed",
    unknown_sources: "Unknown sources",
    missing_citations: "Missing citations",
    no_retrieved_sources: "No retrieved sources",
  };

  const metrics = [
    {
      label: "Retrieved sources",
      value: validation.retrieved_count,
    },
    {
      label: "Matched citations",
      value: validation.matched_count,
    },
    {
      label: "Unknown citations",
      value: validation.unknown_count,
    },
  ];

  const unknownUrls = validation.unknown_urls ?? [];

  return (
    <section className="mt-5 rounded-xl border border-line bg-panel p-4">
      <div className="flex items-center justify-between gap-3">
        <h3 className="text-sm font-medium text-fg">
          Citation validation
        </h3>

        <span
          className={`text-xs font-medium ${
            passed ? "text-ok" : "text-bad"
          }`}
        >
          {labels[validation.status] ?? validation.status}
        </span>
      </div>

      <div className="mt-4 grid grid-cols-3 gap-3">
        {metrics.map((metric) => (
          <div
            key={metric.label}
            className="rounded-lg border border-line bg-sunken p-3"
          >
            <p className="text-xs text-fg-3">
              {metric.label}
            </p>

            <p className="mt-2 text-xl font-semibold tabular-nums text-fg">
              {metric.value ?? "—"}
            </p>
          </div>
        ))}
      </div>

      {unknownUrls.length > 0 && (
        <div className="mt-4">
          <p className="text-xs font-medium text-bad">
            Unrecognized source URLs
          </p>

          <ul className="mt-2 space-y-2">
            {unknownUrls.map((url) => (
              <li
                key={url}
                className="break-all font-mono text-xs text-fg-2"
              >
                {url}
              </li>
            ))}
          </ul>
        </div>
      )}

      <p className="mt-3 text-xs text-fg-3">
        Checks citations against retrieved source URLs.
        Does not independently verify scientific claims.
      </p>
    </section>
  );
}