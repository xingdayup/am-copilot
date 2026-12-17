import { Fragment, useMemo } from "react";
import { Quote } from "lucide-react";
import { parseExecutiveBrief, tokenizeInline } from "../utils/parseAnswer";

function getPerspectivePalette(perspective) {
  if (perspective === "AM") {
    return {
      bg: "var(--accent-soft)",
      border: "var(--accent-line)",
      color: "var(--accent)",
      tag: "AM",
    };
  }
  if (perspective === "ABO") {
    return {
      bg: "var(--cobalt-soft)",
      border: "var(--cobalt-line)",
      color: "var(--cobalt)",
      tag: "ABO",
    };
  }
  if (perspective === "原文") {
    return {
      bg: "var(--brass-soft)",
      border: "var(--brass-line)",
      color: "var(--brass)",
      tag: "原档",
    };
  }
  return {
    bg: "var(--bg-band)",
    border: "var(--line-strong)",
    color: "var(--ink-2)",
    tag: perspective || null,
  };
}

function CitationRef({ token, highlightedCaseId, onCitationClick }) {
  const pal = getPerspectivePalette(token.perspective);
  const isHighlighted = highlightedCaseId && highlightedCaseId === token.caseId;

  return (
    <button
      type="button"
      data-case-id={token.caseId}
      onClick={(e) => {
        e.stopPropagation();
        onCitationClick?.(token.caseId);
      }}
      title={`点击在右侧查阅 ${token.caseId}${token.leader ? `（${token.leader}）` : ""} 完整原档与引文`}
      className={`pressable inline-flex items-center gap-1 mx-0.5 px-1.5 py-[1px] rounded-[3px] text-[11.5px] font-medium align-baseline cursor-pointer ${
        isHighlighted ? "animate-cite-pulse" : ""
      }`}
      style={{
        background: pal.bg,
        border: `1px solid ${pal.border}`,
        color: pal.color,
        lineHeight: 1.48,
      }}
    >
      <span className="font-mono font-semibold tracking-tight">{token.caseId}</span>
      {token.leader && (
        <>
          <span className="opacity-40">·</span>
          <span className="max-w-[84px] truncate">{token.leader}</span>
        </>
      )}
      {pal.tag && (
        <span
          className="text-[10px] font-semibold px-1 rounded-[2px]"
          style={{
            background: "color-mix(in oklch, currentColor 11%, transparent)",
          }}
        >
          {pal.tag}
        </span>
      )}
    </button>
  );
}

function InlineText({ text, highlightedCaseId, onCitationClick }) {
  const tokens = useMemo(() => tokenizeInline(text), [text]);
  return tokens.map((tok, idx) => {
    if (tok.type === "citation") {
      return (
        <CitationRef
          key={idx}
          token={tok}
          highlightedCaseId={highlightedCaseId}
          onCitationClick={onCitationClick}
        />
      );
    }
    if (tok.type === "bold") {
      return (
        <strong key={idx} className="font-semibold" style={{ color: "var(--ink)" }}>
          {tok.value}
        </strong>
      );
    }
    if (tok.type === "code") {
      return (
        <code
          key={idx}
          className="px-1.5 py-0.5 rounded-[3px] text-[12px] font-mono"
          style={{
            background: "var(--bg-band)",
            border: "1px solid var(--line)",
            color: "var(--ink)",
          }}
        >
          {tok.value}
        </code>
      );
    }
    return <Fragment key={idx}>{tok.value}</Fragment>;
  });
}

export default function AnswerRenderer({
  text,
  streaming,
  highlightedCaseId,
  onCitationClick,
}) {
  const { summary, blocks } = useMemo(() => parseExecutiveBrief(text), [text]);

  if (!text) return null;

  return (
    <div className="space-y-4 max-w-[68ch]">
      {/* Elevated Executive Summary Strip (TL;DR) */}
      {summary && (
        <div
          className="rounded-[4px] px-4 py-3.5 animate-fade-in"
          style={{
            background: "var(--accent-soft)",
            border: "1px solid var(--accent-line)",
          }}
        >
          <div
            className="text-[11px] font-mono font-semibold tracking-[0.12em] uppercase mb-1.5"
            style={{ color: "var(--accent)" }}
          >
            EXECUTIVE SUMMARY · 核心结论
          </div>
          <p
            className="text-[14.5px] leading-[1.7] font-medium"
            style={{ color: "var(--ink)" }}
          >
            <InlineText
              text={summary}
              highlightedCaseId={highlightedCaseId}
              onCitationClick={onCitationClick}
            />
          </p>
        </div>
      )}

      {/* Structured Editorial Blocks */}
      <div className="space-y-3.5 text-[14.5px] leading-[1.75]" style={{ color: "var(--ink)" }}>
        {blocks.map((block, idx) => {
          if (block.type === "heading") {
            const isMajor = block.level <= 2;
            const isAdvice = block.tone === "advice";
            const isBoundary = block.tone === "boundary";

            if (isMajor) {
              return (
                <div
                  key={idx}
                  className={idx === 0 && !summary ? "pt-1" : "pt-5"}
                  style={
                    idx > 0 || summary
                      ? { borderTop: "1px solid var(--line)" }
                      : undefined
                  }
                >
                  <div className="flex items-center justify-between gap-2">
                    <h3
                      className="font-serif-display text-[17px] font-bold tracking-[-0.01em]"
                      style={{
                        color: isAdvice
                          ? "var(--accent)"
                          : isBoundary
                            ? "var(--brass)"
                            : "var(--ink)",
                      }}
                    >
                      {block.title}
                    </h3>
                    {isAdvice && (
                      <span
                        className="font-mono text-[10.5px] uppercase tracking-[0.08em]"
                        style={{ color: "var(--accent)" }}
                      >
                        AM ACTION
                      </span>
                    )}
                  </div>
                </div>
              );
            }

            return (
              <h4
                key={idx}
                className="text-[14px] font-semibold pt-2 tracking-[-0.005em]"
                style={{ color: "var(--ink)" }}
              >
                {block.title}
              </h4>
            );
          }

          if (block.type === "quote") {
            return (
              <div
                key={idx}
                className="rounded-[4px] px-3.5 py-2.5 text-[13px] leading-[1.65] flex items-start gap-2.5"
                style={{
                  background: "var(--bg-band)",
                  border: "1px solid var(--line)",
                  color: "var(--ink-2)",
                }}
              >
                <Quote
                  size={13}
                  className="shrink-0 mt-1"
                  style={{ color: "var(--ink-3)" }}
                />
                <div className="min-w-0">
                  <span
                    className="font-mono text-[11px] font-semibold mr-2 uppercase"
                    style={{ color: "var(--ink-3)" }}
                  >
                    {block.label}
                  </span>
                  <InlineText
                    text={block.content}
                    highlightedCaseId={highlightedCaseId}
                    onCitationClick={onCitationClick}
                  />
                </div>
              </div>
            );
          }

          if (block.type === "source") {
            return (
              <div
                key={idx}
                className="flex flex-wrap items-center gap-1.5 text-[12.5px]"
                style={{ color: "var(--ink-3)" }}
              >
                <span className="font-mono text-[11px] uppercase">SRC</span>
                <InlineText
                  text={block.content}
                  highlightedCaseId={highlightedCaseId}
                  onCitationClick={onCitationClick}
                />
              </div>
            );
          }

          if (block.type === "ol") {
            const isAdviceList = block.sectionTone === "advice";
            return (
              <ol
                key={idx}
                className={`space-y-3 ${
                  isAdviceList ? "rounded-[4px] p-4" : ""
                }`}
                style={
                  isAdviceList
                    ? {
                        background: "var(--bg-band)",
                        border: "1px solid var(--line)",
                      }
                    : undefined
                }
              >
                {block.items.map((item, j) => (
                  <li key={j} className="space-y-1.5">
                    <div className="flex items-start gap-3">
                      <span
                        className="font-mono text-[11.5px] font-semibold min-w-[22px] pt-[3px] shrink-0"
                        style={{
                          color: isAdviceList ? "var(--accent)" : "var(--ink-3)",
                        }}
                      >
                        {String(item.num).padStart(2, "0")}
                      </span>
                      <div className="min-w-0 flex-1">
                        <InlineText
                          text={item.text}
                          highlightedCaseId={highlightedCaseId}
                          onCitationClick={onCitationClick}
                        />
                        {item.evidence && (
                          <div
                            className="mt-1.5 px-3 py-2 rounded-[4px] text-[12.5px] leading-[1.6] flex items-start gap-2"
                            style={{
                              background: "var(--bg)",
                              border: "1px solid var(--line)",
                              color: "var(--ink-2)",
                            }}
                          >
                            <span
                              className="font-mono text-[10.5px] font-semibold shrink-0 mt-[2px]"
                              style={{ color: "var(--ink-3)" }}
                            >
                              依据
                            </span>
                            <span className="min-w-0">
                              <InlineText
                                text={item.evidence}
                                highlightedCaseId={highlightedCaseId}
                                onCitationClick={onCitationClick}
                              />
                            </span>
                          </div>
                        )}
                      </div>
                    </div>
                  </li>
                ))}
              </ol>
            );
          }

          if (block.type === "ul") {
            return (
              <ul key={idx} className="space-y-2.5">
                {block.items.map((item, j) => (
                  <li key={j} className="flex items-start gap-3">
                    <span
                      className="w-1.5 h-1.5 rounded-[1px] shrink-0 mt-[10px]"
                      style={{ background: "var(--accent)" }}
                    />
                    <div className="min-w-0 flex-1">
                      <InlineText
                        text={item.text}
                        highlightedCaseId={highlightedCaseId}
                        onCitationClick={onCitationClick}
                      />
                      {item.evidence && (
                        <div
                          className="mt-1.5 px-3 py-2 rounded-[4px] text-[12.5px] leading-[1.6] flex items-start gap-2"
                          style={{
                            background: "var(--bg-band)",
                            border: "1px solid var(--line)",
                            color: "var(--ink-2)",
                          }}
                        >
                          <span
                            className="font-mono text-[10.5px] font-semibold shrink-0 mt-[2px]"
                            style={{ color: "var(--ink-3)" }}
                          >
                            依据
                          </span>
                          <span>
                            <InlineText
                              text={item.evidence}
                              highlightedCaseId={highlightedCaseId}
                              onCitationClick={onCitationClick}
                            />
                          </span>
                        </div>
                      )}
                    </div>
                  </li>
                ))}
              </ul>
            );
          }

          return (
            <p key={idx} className="whitespace-pre-line">
              <InlineText
                text={block.content}
                highlightedCaseId={highlightedCaseId}
                onCitationClick={onCitationClick}
              />
            </p>
          );
        })}

        {streaming && <span className="stream-caret" aria-label="正在生成简报" />}
      </div>
    </div>
  );
}
