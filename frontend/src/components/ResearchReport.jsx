import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

export default function ResearchReport({ content }) {
  return (
    <div
      className="
        research-markdown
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
        [&_table]:w-full
        [&_table]:border-collapse
        [&_th]:border
        [&_th]:border-line
        [&_th]:bg-raised
        [&_th]:p-2
        [&_th]:text-left
        [&_td]:border
        [&_td]:border-line
        [&_td]:p-2
        [&_pre]:overflow-x-auto
        [&_pre]:rounded-lg
        [&_pre]:bg-raised
        [&_pre]:p-3
      "
    >
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        skipHtml
        disallowedElements={["img"]}
        components={{
          table: ({ children }) => (
            <div className="overflow-x-auto">
              <table>{children}</table>
            </div>
          ),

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