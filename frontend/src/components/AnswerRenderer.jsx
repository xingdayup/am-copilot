import { Fragment, useMemo } from "react";
import { mainAnswer, parseExecutiveBrief, tokenizeInline } from "../utils/parseAnswer";

export default function AnswerRenderer({ text, citations, onCitationClick, streaming = false }) {
  const { summary, blocks } = useMemo(() => parseExecutiveBrief(mainAnswer(text)), [text]);

  function inline(line) {
    return tokenizeInline(line).map((token, i) => {
      if (token.type === "bold") return <strong key={i}>{token.value}</strong>;
      if (token.type === "code") return <code key={i}>{token.value}</code>;
      if (token.type === "citation") {
        const index = citations.findIndex((c) => c.caseId === token.caseId) + 1;
        if (!index) return null;
        return (
          <button
            key={i}
            type="button"
            className="ref-number"
            data-case-id={token.caseId}
            aria-label={"查看引用 " + index + " 的原文"}
            title={"查看出处 · " + (citations[index - 1]?.leader || "引用 " + index)}
            onClick={() => onCitationClick(token.caseId)}
          >
            {index}
          </button>
        );
      }
      return <Fragment key={i}>{token.value}</Fragment>;
    });
  }

  return (
    <div className={`answer${streaming ? " is-streaming" : ""}`}>
      {summary && (
        <div className="conclusion">
          <p>{inline(summary)}</p>
        </div>
      )}
      {blocks.map((b, i) => {
        if (b.type === "heading") {
          return b.level <= 2 ? (
            <h3 key={i} className="answer-h2">
              {b.title}
            </h3>
          ) : (
            <h4 key={i} className="answer-h3">
              {b.title}
            </h4>
          );
        }
        if (b.type === "table") {
          return (
            <div key={i} className="answer-table-wrap">
              <table className="answer-table">
                <thead>
                  <tr>
                    {b.headers.map((h, j) => (
                      <th key={j}>{inline(h)}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {b.rows.map((row, r) => (
                    <tr key={r}>
                      {row.map((cell, c) => (
                        <td key={c}>{inline(cell)}</td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          );
        }
        if (b.items) {
          return (
            <div key={i} className="answer-list">
              {b.items.map((item, j) => (
                <div key={j}>
                  {item.num ? <span className="ordinal">{item.num}</span> : <span className="bullet-dot" />}
                  <div className="min-w-0 flex-1">
                    {inline(item.text.replace(/^(\*\*[^*]+\*\*)　/, "$1。"))}
                    {item.evidence && <p className="excerpt">{inline(item.evidence)}</p>}
                  </div>
                </div>
              ))}
            </div>
          );
        }
        if (b.type === "quote") {
          return (
            <blockquote key={i} className="excerpt">
              {inline(b.content)}
            </blockquote>
          );
        }
        if (b.content?.startsWith("“")) {
          return (
            <blockquote key={i} className="dialogue">
              {inline(b.content)}
            </blockquote>
          );
        }
        return (
          <p key={i} className={b.content?.includes("________") ? "worksheet" : undefined}>
            {inline(b.content)}
          </p>
        );
      })}
      {streaming && text && <span className="stream-caret" aria-hidden="true" />}
    </div>
  );
}
