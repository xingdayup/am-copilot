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
  return tokens;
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

export function formatCoachingBrief(question, answer, trace) {
  const diag = trace?.steps?.find((s) => s.step === "diagnose")?.detail;
  const citations = extractCitations(answer);
  const lines = ["【AM COPILOT 战略备课简报】", `提问：${question}`];
  if (diag?.core_problems?.length) {
    lines.push(`聚焦问题：${diag.core_problems.join(" / ")}`);
  }
  if (citations.length) {
    lines.push(
      `引用档案：${citations.map((c) => `${c.caseId}${c.leader ? `(${c.leader})` : ""}`).join("、")}`
    );
  }
  lines.push("", answer || "");
  return lines.join("\n");
}
