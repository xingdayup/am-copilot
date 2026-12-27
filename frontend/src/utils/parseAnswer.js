/**
 * Executive Brief parser for AM Copilot structured responses.
 * Extracts TL;DR executive summary (`> 核心结论：...`), sections, lists,
 * evidence quotes, and interactive `[CASE_ID | 领导人 | 视角]` tokens.
 */

const CITE_REGEX =
  /(?:[\[【]\s*(CASE[A-Z0-9]+)\s*(?:[|｜]\s*([^|｜\]】]+?))?(?:\s*[|｜]\s*([^\]】]+?))?\s*[\]】])|\b(CASE\d{4,}|CASE[A-F0-9]{8})\b/g;

export function normalizePerspective(raw) {
  if (!raw) return null;
  const s = raw.trim();
  if (/原文|简介|事实|原档/.test(s)) return "原文";
  if (/^AM$/i.test(s) || s.includes("AM")) return "AM";
  if (/^ABO$/i.test(s) || s.includes("ABO")) return "ABO";
  return s;
}

export function extractCitations(text) {
  if (!text) return [];
  const map = new Map();
  let match;
  CITE_REGEX.lastIndex = 0;

  while ((match = CITE_REGEX.exec(text)) !== null) {
    const caseId = (match[1] || match[4] || "").trim().toUpperCase();
    if (!caseId) continue;
    const leader = match[2] ? match[2].trim() : "";
    const perspective = normalizePerspective(match[3]);

    if (!map.has(caseId)) {
      map.set(caseId, {
        caseId,
        leader,
        perspectives: perspective ? [perspective] : [],
        count: 1,
      });
    } else {
      const entry = map.get(caseId);
      entry.count += 1;
      if (!entry.leader && leader) entry.leader = leader;
      if (perspective && !entry.perspectives.includes(perspective)) {
        entry.perspectives.push(perspective);
      }
    }
  }
  return Array.from(map.values());
}

export function tokenizeInline(line) {
  const tokens = [];
  if (!line) return tokens;

  const inlineRegex =
    /(?:[\[【]\s*(CASE[A-Z0-9]+)\s*(?:[|｜]\s*([^|｜\]】]+?))?(?:\s*[|｜]\s*([^\]】]+?))?\s*[\]】])|\b(CASE\d{4,}|CASE[A-F0-9]{8})\b|\*\*(.+?)\*\*|`([^`]+)`/g;

  let lastIndex = 0;
  let match;
  while ((match = inlineRegex.exec(line)) !== null) {
    if (match.index > lastIndex) {
      tokens.push({ type: "text", value: line.slice(lastIndex, match.index) });
    }
    if (match[1] || match[4]) {
      const caseId = (match[1] || match[4]).trim().toUpperCase();
      tokens.push({
        type: "citation",
        caseId,
        leader: match[2] ? match[2].trim() : "",
        perspective: normalizePerspective(match[3]),
      });
    } else if (match[5] !== undefined) {
      tokens.push({ type: "bold", value: match[5] });
    } else if (match[6] !== undefined) {
      tokens.push({ type: "code", value: match[6] });
    }
    lastIndex = inlineRegex.lastIndex;
  }

  if (lastIndex < line.length) {
    tokens.push({ type: "text", value: line.slice(lastIndex) });
  }

  // LLM often wraps case IDs in backticks or bold inside Markdown tables;
  // keep those citations clickable instead of swallowing them as code/bold.
  const unwrapped = tokens.flatMap((token) => {
    if (token.type !== "bold" && token.type !== "code") return [token];
    const inner = tokenizeInline(token.value);
    if (!inner.some((t) => t.type === "citation")) return [token];
    return inner.map((t) => (t.type === "citation" ? t : { type: "text", value: t.value }));
  });

  return stripCitationBrackets(unwrapped);
}

const BRACKET_PAIRS = { "(": ")", "（": "）", "[": "]", "【": "】" };

/** Drop paired parentheses/brackets directly wrapping a citation so it reads as a bare number. */
export function stripCitationBrackets(tokens) {
  const out = [...tokens];
  for (let i = 1; i < out.length - 1; i += 1) {
    if (out[i].type !== "citation") continue;
    const prev = out[i - 1];
    const next = out[i + 1];
    if (prev.type !== "text" || next.type !== "text") continue;
    const open = Object.keys(BRACKET_PAIRS).find((k) => prev.value.endsWith(k));
    if (!open || !next.value.startsWith(BRACKET_PAIRS[open])) continue;
    out[i - 1] = { ...prev, value: prev.value.slice(0, -1) };
    out[i + 1] = { ...next, value: next.value.slice(1) };
  }
  return out.filter((t) => t.type === "citation" || t.value !== "");
}

/**
 * Split answer into an optional top executive summary + structured content sections.
 */
export function parseExecutiveBrief(text) {
  if (!text) return { summary: "", blocks: [] };

  const lines = text.replace(/\r\n/g, "\n").split("\n");
  let summary = "";
  const bodyLines = [];

  for (let idx = 0; idx < lines.length; idx++) {
    const t = lines[idx].trim();
    if (!summary && idx <= 3) {
      const m = t.match(/^>?\s*(?:\*\*)?核心结论(?:\*\*)?[：:]\s*(.+)$/);
      if (m) {
        summary = m[1].trim();
        continue;
      }
    }
    bodyLines.push(lines[idx]);
  }

  const blocks = [];
  let i = 0;
  let currentSectionTone = "default";

  while (i < bodyLines.length) {
    const trimmed = bodyLines[i].trim();
    if (!trimmed) {
      i += 1;
      continue;
    }

    if (/^([-*_]){3,}$/.test(trimmed)) {
      i += 1;
      continue;
    }

    const headingMatch = trimmed.match(/^(#{1,4})\s+(.+)$/);
    if (headingMatch) {
      const level = headingMatch[1].length;
      const title = headingMatch[2].replace(/\*\*/g, "").trim();
      const isAdvice = /赋能建议|赋能启发|选型建议|给\s*AM|进一步聚焦/.test(title);
      const isMaterial = /物料|附件|资料|时效边界/.test(title);
      const isBoundary = /边界/.test(title);
      const tone = isBoundary
        ? "boundary"
        : isAdvice
          ? "advice"
          : isMaterial
            ? "material"
            : "default";
      if (level <= 2) currentSectionTone = tone;
      blocks.push({ type: "heading", level, title, tone });
      i += 1;
      continue;
    }

    const boldTitleMatch = trimmed.match(/^\*\*([^*]{2,36})\*\*[：:]?$/);
    if (boldTitleMatch) {
      const title = boldTitleMatch[1].trim();
      const isAdvice = /赋能建议|赋能启发|给\s*AM|进一步聚焦/.test(title);
      const isMaterial = /物料|附件|资料|边界/.test(title);
      const tone = isAdvice ? "advice" : isMaterial ? "material" : "default";
      blocks.push({ type: "heading", level: 3, title, tone });
      i += 1;
      continue;
    }

    // Evidence quote line
    const quoteMatch = trimmed.match(/^(?:[-*•]\s*)?(?:\*\*)?原文依据(?:\*\*)?[：:]\s*(.+)$/);
    if (quoteMatch) {
      blocks.push({
        type: "quote",
        label: "原文依据",
        content: quoteMatch[1].trim(),
      });
      i += 1;
      continue;
    }

    if (trimmed.startsWith("|")) {
      const tableLines = [];
      while (i < bodyLines.length && bodyLines[i].trim().startsWith("|")) {
        tableLines.push(bodyLines[i].trim());
        i += 1;
      }
      const parseRow = (row) =>
        row
          .replace(/^\||\|$/g, "")
          .split("|")
          .map((cell) => cell.trim());
      if (tableLines.length >= 2) {
        const headers = parseRow(tableLines[0]);
        const rows = tableLines
          .slice(1)
          .filter((r) => !/^[:\-\s|]+$/.test(r))
          .map(parseRow);
        blocks.push({ type: "table", headers, rows });
        continue;
      }
      blocks.push({ type: "paragraph", content: tableLines.join("\n") });
      continue;
    }

    if (trimmed.startsWith(">")) {
      const qLines = [];
      while (i < bodyLines.length && bodyLines[i].trim().startsWith(">")) {
        qLines.push(bodyLines[i].trim().replace(/^>\s?/, ""));
        i += 1;
      }
      blocks.push({ type: "quote", label: "摘录", content: qLines.join(" ") });
      continue;
    }

    // Source line
    const sourceMatch = trimmed.match(/^(?:[-*•]\s*)?(?:\*\*)?出处(?:\*\*)?[：:]\s*(.+)$/);
    if (sourceMatch) {
      blocks.push({ type: "source", content: sourceMatch[1].trim() });
      i += 1;
      continue;
    }

    // Numbered list item (keep single items if followed immediately by 原文依据)
    const numMatch = trimmed.match(/^(\d+)[.、)]\s+(.+)$/);
    if (numMatch) {
      const items = [];
      while (i < bodyLines.length) {
        const cur = bodyLines[i].trim();
        const m = cur.match(/^(\d+)[.、)]\s+(.+)$/);
        if (!m) break;
        const item = { num: m[1], text: m[2], evidence: null };
        // Look ahead 1 line for attached 原文依据 or 出处
        let look = i + 1;
        while (look < bodyLines.length && !bodyLines[look].trim()) look += 1;
        if (look < bodyLines.length) {
          const nextLine = bodyLines[look].trim();
          const evMatch = nextLine.match(/^(?:[-*•]\s*)?(?:\*\*)?原文依据(?:\*\*)?[：:]\s*(.+)$/);
          if (evMatch) {
            item.evidence = evMatch[1].trim();
            i = look + 1;
            items.push(item);
            continue;
          }
        }
        items.push(item);
        i += 1;
      }
      blocks.push({ type: "ol", items, sectionTone: currentSectionTone });
      continue;
    }

    // Bullet list items
    if (/^[-*•]\s+/.test(trimmed)) {
      const items = [];
      while (i < bodyLines.length) {
        const cur = bodyLines[i].trim();
        if (!/^[-*•]\s+/.test(cur)) break;
        if (/^[-*•]\s+(?:\*\*)?(?:原文依据|出处)(?:\*\*)?[：:]/.test(cur)) break;
        const item = { text: cur.replace(/^[-*•]\s+/, ""), evidence: null };
        let look = i + 1;
        while (look < bodyLines.length && !bodyLines[look].trim()) look += 1;
        if (look < bodyLines.length) {
          const nextLine = bodyLines[look].trim();
          const evMatch = nextLine.match(/^(?:[-*•]\s*)?(?:\*\*)?原文依据(?:\*\*)?[：:]\s*(.+)$/);
          if (evMatch) {
            item.evidence = evMatch[1].trim();
            i = look + 1;
            items.push(item);
            continue;
          }
        }
        items.push(item);
        i += 1;
      }
      if (items.length) {
        blocks.push({ type: "ul", items, sectionTone: currentSectionTone });
        continue;
      }
    }

    // Plain paragraph
    const para = [trimmed];
    i += 1;
    while (i < bodyLines.length) {
      const next = bodyLines[i].trim();
      if (
        !next ||
        /^#{1,4}\s+/.test(next) ||
        /^[-*•]\s+/.test(next) ||
        /^\d+[.、)]\s+/.test(next) ||
        /^>/.test(next) ||
        next.startsWith("|") ||
        /^([-*_]){3,}$/.test(next) ||
        /^\*\*[^*]{2,36}\*\*[：:]?$/.test(next) ||
        /^(?:\*\*)?(?:原文依据|出处)(?:\*\*)?[：:]/.test(next)
      ) {
        break;
      }
      para.push(next);
      i += 1;
    }
    blocks.push({ type: "paragraph", content: para.join("\n") });
  }

  return { summary, blocks };
}

// Keep quotations in the full transcript for verification, including older conversations.
export function mainAnswer(text = "") {
  let evidence = false;
  return text.split("\n").filter(line => {
    if (line.startsWith("## ")) {
      evidence = /^## (案例原档摘录|做法与案例依据|案例对照)\s*$/.test(line);
    } else if (evidence && /^(本次只检索|外部检索|资料读取暂时失败)/.test(line)) {
      evidence = false;
    }
    return !evidence;
  }).join("\n").trim();
}

export function sourceQuotes(brief, id) {
  const steps = brief?.trace?.steps || [];
  const evidence = steps.find(s => s.step === "retrieve")?.detail?.evidence || [];
  const selected = steps.find(s => s.step === "generate")?.detail?.selected;
  return evidence.filter(e => e.case_id === id && (selected
    ? selected.some(s => s.case_id === id && s.field === e.field && s.offset === e.offset)
    : brief.text.includes(e.evidence_quote)));
}

export function copyText(answer) {
  return mainAnswer(answer).split("\n").map(line => tokenizeInline(line)
    .map(t => t.type === "citation" ? "" : t.value).join("").trimEnd()
    .replace(/^## |^> /,"")).join("\n").replace(/\n{3,}/g,"\n\n");
}
