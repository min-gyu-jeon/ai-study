import React, { useRef } from "react";
import Markdown from "react-markdown";
import gfm from "remark-gfm";
import highlight from "rehype-highlight";
function Block({ children }) {
  const ref = useRef();
  return (
    <div className="codeBlock">
      <button
        onClick={(e) => {
          const b = e.currentTarget;
          navigator.clipboard.writeText(ref.current.innerText).then(
            () => (b.innerText = "복사됨"),
            () => (b.innerText = "복사 실패"),
          );
        }}
      >
        복사
      </button>
      <pre ref={ref}>{children}</pre>
    </div>
  );
}
export default function Answer({ text }) {
  return (
    <div className="md">
      <Markdown
        remarkPlugins={[gfm]}
        rehypePlugins={[highlight]}
        skipHtml
        components={{
          pre: Block,
          img: ({ alt }) => <i>{alt}</i>,
          a: ({ href, children }) =>
            /^https?:/.test(href) ? (
              <a href={href} target="_blank" rel="noreferrer">
                {children}
              </a>
            ) : (
              <span>{children}</span>
            ),
        }}
      >
        {text}
      </Markdown>
    </div>
  );
}
