import { Fragment, useMemo } from "react";

function renderInline(line) {
  const parts = [];
  const rx = /\*\*(.+?)\*\*/g;
  let last = 0;
  let m;
  while ((m = rx.exec(line)) !== null) {
    if (m.index > last) parts.push(line.slice(last, m.index));
    parts.push(
      <strong key={m.index} className="font-semibold" style={{ color: "var(--ink)" }}>
        {m[1]}
      </strong>
    );
    last = rx.lastIndex;
  }
  if (last < line.length) parts.push(line.slice(last));
  return parts.length ? parts : line;
}

/**
 * Clean lightweight formatter for raw case archive markdown text so
 * `###`, `####`, and `- **label:**` read like an archival document rather than raw syntax.
 */
export default function CaseTextView({ content }) {
  const lines = useMemo(() => {
    if (!content) return [];
    return content.replace(/\r\n/g, "\n").split("\n");
  }, [content]);

  if (!lines.length) {
    return (
      <p className="text-[12.5px]" style={{ color: "var(--ink-3)" }}>
        无正文内容
      </p>
    );
  }

  return (
    <div className="space-y-2 text-[12.5px] leading-[1.75]" style={{ color: "var(--ink-2)" }}>
      {lines.map((raw, idx) => {
        const t = raw.trim();
        if (!t) return <div key={idx} className="h-1" />;

        const hMatch = t.match(/^(#{1,5})\s+(.+)$/);
        if (hMatch) {
          const level = hMatch[1].length;
          return (
            <div
              key={idx}
              className={`font-semibold ${level <= 3 ? "text-[13.5px] pt-2" : "text-[12.5px] pt-1"}`}
              style={{ color: "var(--ink)" }}
            >
              {hMatch[2].replace(/\*\*/g, "")}
            </div>
          );
        }

        if (/^[-*•]\s+/.test(t)) {
          return (
            <div key={idx} className="flex items-start gap-2 pl-1">
              <span
                className="w-1 h-1 rounded-full shrink-0 mt-[10px]"
                style={{ background: "var(--ink-3)" }}
              />
              <span className="min-w-0 flex-1">{renderInline(t.replace(/^[-*•]\s+/, ""))}</span>
            </div>
          );
        }

        return (
          <p key={idx} className="break-words">
            <Fragment>{renderInline(t)}</Fragment>
          </p>
        );
      })}
    </div>
  );
}
