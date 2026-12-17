import ReactMarkdown from "react-markdown";

export default function ResearchReport({ content }) {
  return (
    <div
      className="
        mt-4 space-y-3 break-words text-[15px] leading-relaxed
        text-fg
        [&_h1]:text-2xl
        [&_h2]:text-xl
        [&_h3]:text-lg
        [&_h4]:text-base
        [&_h1]:font-semibold
        [&_h2]:font-semibold
        [&_h3]:font-semibold
        [&_h4]:font-semibold
        [&_ul]:list-disc
        [&_ol]:list-decimal
        [&_ul]:pl-5
        [&_ol]:pl-5
        [&_li]:mt-1
        [&_hr]:border-line
      "
    >
      <ReactMarkdown
        skipHtml
        disallowedElements={["img"]}
        components={{
          a: ({ href, children }) =>
            href && /^https?:\/\//i.test(href) ? (
              <a
                href={href}
                target="_blank"
                rel="noopener noreferrer"
                className="break-all text-run hover:underline"
              >
                {children}
              </a>
            ) : (
              <span>{children}</span>
            ),
        }}
      >
        {content}
      </ReactMarkdown>
    </div>
  );
}