import { useEffect, useRef, useState } from "react";
import {
  ArrowDown,
  ArrowRight,
  ArrowUpRight,
  Check,
  Clock,
  Copy,
  FileText,
  PanelRightClose,
  PanelRightOpen,
  RefreshCw,
} from "lucide-react";
import AnswerRenderer from "./AnswerRenderer";
import EvidenceDossier from "./EvidenceDossier";
import {
  briefingIndex,
  INTENT_META,
  QUICK_SCOPE_CHIPS,
  STRATEGY_LABELS,
} from "../data/presets";
import { extractCitations, formatCoachingBrief } from "../utils/parseAnswer";

function buildFollowUps(brief) {
  const diag = brief?.trace?.steps?.find((s) => s.step === "diagnose")?.detail;
  if (!diag) return [];
  const list = [];
  const intent = diag.intent;
  const problems = diag.core_problems || [];
  const person = diag.hard_filters?.person_name;

  if (intent === "vague") {
    const topic = diag.hard_filters?.topic || problems[0] || "该主题";
    list.push(`${topic}在引流获客与日常运营节奏上有哪些具体案例做法？`);
    list.push(`围绕${topic}，AM 在辅导团队转化留存时应重点抓哪些动作？`);
    return list;
  }
  if (intent === "person" && person) {
    const name = Array.isArray(person) ? person[0] : person;
    if (name) {
      list.push(`${name}在辅导或转型中遇到过哪些关键挑战？`);
      list.push(`如何把${name}的核心做法迁移给 EM 以下的领导人？`);
    }
    return list.slice(0, 2);
  }
  if (intent === "material") {
    list.push("结合上述物料，帮我梳理一套 30 分钟的团队宣导备课提纲");
    return list;
  }
  if (problems[0]) {
    list.push(`针对「${problems[0]}」，AM 第一次一对一沟通该如何开场？`);
  }
  const cites = extractCitations(brief?.text || "");
  if (cites.length >= 2) {
    list.push(`对比 ${cites[0].caseId} 与 ${cites[1].caseId} 的具体落地差异`);
  } else {
    list.push("将以上经验浓缩成一份 3 步走的一对一辅导提纲");
  }
  return list.slice(0, 2);
}

function LiveExecutionRail({ brief }) {
  const [now, setNow] = useState(Date.now());
  const streaming = Boolean(brief?.streaming);

  useEffect(() => {
    if (!streaming) return;
    const id = setInterval(() => setNow(Date.now()), 120);
    return () => clearInterval(id);
  }, [streaming]);

  const steps = brief?.trace?.steps || [];
  const dStep = steps.find((s) => s.step === "diagnose");
  const rStep = steps.find((s) => s.step === "retrieve");
  const gStep = steps.find((s) => s.step === "generate");

  const elapsed = brief?.startedAt
    ? (((brief.finishedAt || now) - brief.startedAt) / 1000).toFixed(1)
    : "0.0";

  const stages = [
    { key: "d", num: "01", label: "意图诊断", done: Boolean(dStep) },
    { key: "r", num: "02", label: "检索路由", done: Boolean(rStep) },
    { key: "g", num: "03", label: "简报生成", done: Boolean(gStep) || (!streaming && Boolean(brief?.text)) },
  ];

  const strategy = rStep?.detail?.strategy
    ? STRATEGY_LABELS[rStep.detail.strategy] || rStep.detail.strategy
    : null;

  return (
    <div className="mb-5">
      <div className="flex flex-wrap items-center justify-between gap-2 text-[11.5px] font-mono">
        <div className="flex items-center gap-3 flex-wrap">
          {stages.map((st, idx) => {
            const active =
              streaming &&
              !st.done &&
              (idx === 0 || stages[idx - 1].done);
            return (
              <span
                key={st.key}
                className="inline-flex items-center gap-1.5"
                style={{
                  color: st.done
                    ? "var(--ok)"
                    : active
                      ? "var(--accent)"
                      : "var(--ink-3)",
                  fontWeight: active || st.done ? 600 : 400,
                }}
              >
                <span>{st.done ? "✓" : st.num}</span>
                <span>{st.label}</span>
              </span>
            );
          })}
          {strategy && (
            <span
              className="hidden sm:inline px-1.5 py-0.5 rounded-[2px] text-[10.5px]"
              style={{
                background: "var(--bg-band)",
                color: "var(--ink-2)",
              }}
            >
              {strategy}
            </span>
          )}
          {rStep?.detail?.filter_mode === "soft_fallback" && (
            <span
              className="px-1.5 py-0.5 rounded-[2px] text-[10.5px]"
              style={{
                background: "var(--brass-soft)",
                color: "var(--brass)",
              }}
            >
              硬条件软降级补充
            </span>
          )}
        </div>

        <span className="inline-flex items-center gap-1 tabular-nums" style={{ color: "var(--ink-3)" }}>
          <Clock size={11.5} />
          <span>{elapsed}s</span>
        </span>
      </div>

      <div
        className={`mt-2 h-[2px] w-full ${streaming ? "rail-progress" : ""}`}
        style={{ background: "var(--line)" }}
      >
        {!streaming && (
          <div
            className="h-full transition-all duration-300"
            style={{
              width: brief?.error ? "100%" : "100%",
              background: brief?.error ? "var(--danger)" : "var(--accent)",
              opacity: brief?.error ? 0.65 : 0.4,
            }}
          />
        )}
      </div>
    </div>
  );
}

export default function BriefingDesk({
  stats,
  messages,
  streaming,
  draftInput,
  onDraftChange,
  onSend,
  selectedBriefId,
  onSelectBrief,
  dossierOpen,
  onToggleDossier,
  dossierTab,
  onDossierTabChange,
  activeCaseId,
  onOpenCaseReader,
  onNotify,
  onSwitchView,
}) {
  const [copiedKey, setCopiedKey] = useState(null);
  const [showScrollBtn, setShowScrollBtn] = useState(false);

  const streamRef = useRef(null);
  const heroInputRef = useRef(null);
  const followInputRef = useRef(null);
  const pinnedRef = useRef(true);

  // Pair user + assistant messages into numbered Research Briefs
  const briefs = [];
  for (let i = 0; i < messages.length; i++) {
    if (messages[i].role === "user") {
      const next = messages[i + 1]?.role === "assistant" ? messages[i + 1] : null;
      briefs.push({
        index: briefs.length + 1,
        question: messages[i],
        assistant: next,
      });
      if (next) i += 1;
    }
  }

  const activeBrief =
    briefs.find((b) => b.assistant?.id === selectedBriefId)?.assistant ||
    briefs[briefs.length - 1]?.assistant ||
    null;

  // Auto-resize follow-up textarea
  useEffect(() => {
    const el = followInputRef.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 128)}px`;
  }, [draftInput, briefs.length]);

  useEffect(() => {
    const el = streamRef.current;
    if (!el) return;
    const latest = el.querySelector("article:last-child");
    if (latest) latest.scrollIntoView({ block: "start", behavior: "instant" });
  }, [briefs.length, streaming]);

  function handleStreamScroll() {
    const el = streamRef.current;
    if (!el) return;
    const dist = el.scrollHeight - el.scrollTop - el.clientHeight;
    const near = dist < 96;
    pinnedRef.current = near;
    setShowScrollBtn(!near && briefs.length > 0);
  }

  function handleSubmit(e) {
    e?.preventDefault();
    const q = (draftInput || "").trim();
    if (!q || streaming) return;
    pinnedRef.current = true;
    onSend(q);
    onDraftChange("");
  }

  function handleKeyDown(e) {
    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault();
      handleSubmit();
    }
  }

  async function handleCopy(content, key, label) {
    try {
      await navigator.clipboard.writeText(content);
      setCopiedKey(key);
      onNotify?.(label);
      setTimeout(() => setCopiedKey(null), 1800);
    } catch {
      onNotify?.("复制失败，请检查浏览器权限", "error");
    }
  }

  /* ==================== LANDING EDITORIAL VIEW ==================== */
  if (briefs.length === 0) {
    return (
      <div className="h-full overflow-y-auto" style={{ background: "var(--bg)" }}>
        <div className="max-w-[1220px] mx-auto px-5 sm:px-10 py-6 sm:py-8 space-y-8">
          {/* Asymmetric 12-Col Swiss Masthead Grid */}
          <section className="grid grid-cols-1 lg:grid-cols-12 gap-6 lg:gap-10 items-start">
            {/* Left 7 Cols: Title + Architectural Command Desk */}
            <div className="lg:col-span-7 space-y-4">
              <div className="space-y-2">
                <div
                  className="font-mono text-[11px] font-semibold tracking-[0.14em] uppercase"
                  style={{ color: "var(--accent)" }}
                >
                  AMWAY CHINA · STRATEGIC ADVISORY DESK
                </div>
                <h1
                  className="font-serif-display text-[28px] sm:text-[32px] font-bold leading-[1.2] tracking-[-0.02em]"
                  style={{ color: "var(--ink)" }}
                >
                  一线经验检索与备课简报台
                </h1>
                <p
                  className="text-[14px] leading-[1.65] max-w-[54ch]"
                  style={{ color: "var(--ink-2)" }}
                >
                  输入 ABO 业务卡点、领导人姓名、专题玩法或内部物料诉求。系统自动识别意图与硬条件，输出带原档出处的结构化备课简报，支持右侧实时核验案例正文。
                </p>
              </div>

              {/* Central Architectural Command Bar */}
              <form onSubmit={handleSubmit} className="space-y-2.5">
                <div
                  className="rounded-[4px] transition-all duration-150"
                  style={{
                    background: "var(--surface)",
                    border: "1px solid var(--line-strong)",
                    boxShadow: "var(--shadow-sm)",
                  }}
                  onFocus={(e) => {
                    e.currentTarget.style.borderColor = "var(--accent)";
                    e.currentTarget.style.boxShadow =
                      "0 0 0 3px var(--accent-soft), var(--shadow-sm)";
                  }}
                  onBlur={(e) => {
                    if (!e.currentTarget.contains(e.relatedTarget)) {
                      e.currentTarget.style.borderColor = "var(--line-strong)";
                      e.currentTarget.style.boxShadow = "var(--shadow-sm)";
                    }
                  }}
                >
                  <textarea
                    ref={heroInputRef}
                    rows={2}
                    value={draftInput}
                    onChange={(e) => onDraftChange(e.target.value)}
                    onKeyDown={handleKeyDown}
                    placeholder="试试问“读书会怎么吸引新朋友”或“找一份活动海报”"
                    className="w-full bg-transparent border-0 resize-none outline-none px-4 pt-3 pb-1.5 text-[14px] leading-[1.6]"
                    style={{ color: "var(--ink)" }}
                  />
                  <div
                    className="px-3.5 py-2.5 flex flex-wrap items-center justify-between gap-2"
                    style={{
                      borderTop: "1px solid var(--line)",
                      background: "var(--bg)",
                    }}
                  >
                    <div className="flex items-center gap-1.5 flex-wrap">
                      {QUICK_SCOPE_CHIPS.map((chip) => (
                        <button
                          key={chip.label}
                          type="button"
                          onClick={() => {
                            onDraftChange(chip.prefix);
                            heroInputRef.current?.focus();
                          }}
                          className="pressable text-[11.5px] px-2 py-1 rounded-[3px]"
                          style={{
                            background: "var(--surface)",
                            border: "1px solid var(--line)",
                            color: "var(--ink-2)",
                          }}
                          onMouseEnter={(e) => {
                            e.currentTarget.style.borderColor = "var(--accent-line)";
                            e.currentTarget.style.color = "var(--accent)";
                          }}
                          onMouseLeave={(e) => {
                            e.currentTarget.style.borderColor = "var(--line)";
                            e.currentTarget.style.color = "var(--ink-2)";
                          }}
                        >
                          {chip.label}
                        </button>
                      ))}
                    </div>

                    <button
                      type="submit"
                      disabled={streaming || !draftInput.trim()}
                      className="pressable h-8 px-4 rounded-[4px] text-[12.5px] font-semibold inline-flex items-center gap-1.5 disabled:opacity-40"
                      style={{
                        background: "var(--accent)",
                        color: "var(--surface)",
                      }}
                    >
                      <span>生成备课简报</span>
                      <ArrowRight size={14} />
                    </button>
                  </div>
                </div>
              </form>
            </div>

            {/* Right 5 Cols: Live Knowledge Ledger (Printed Monograph Style) */}
            <div
              className="lg:col-span-5 pt-4"
              style={{ borderTop: "2px solid var(--ink)" }}
            >
              <div className="flex items-center justify-between mb-4">
                <span
                  className="font-mono text-[11px] font-bold tracking-[0.12em] uppercase"
                  style={{ color: "var(--ink)" }}
                >
                  KNOWLEDGE LEDGER · 实时资产账本
                </span>
                <span
                  className="font-mono text-[11px]"
                  style={{ color: "var(--ok)" }}
                >
                  LIVE SQLITE
                </span>
              </div>

              <div className="divide-y" style={{ borderColor: "var(--line)" }}>
                {[
                  {
                    label: "内部案例原档",
                    value: stats?.cases ?? "—",
                    sub: `${stats?.full_text_cases ?? "—"} 篇含完整正文`,
                    action: () => onSwitchView("cases"),
                  },
                  {
                    label: "归纳经验与原文摘录",
                    value: stats?.experiences ?? "—",
                    sub: `${stats?.segments ?? "—"} 段资料参与检索`,
                    action: null,
                  },
                  {
                    label: "CMS 物料与活动库",
                    value: stats?.materials ?? "—",
                    sub: `${stats?.case_material_links ?? "—"} 条案例与物料精确关联`,
                    action: () => onSwitchView("materials"),
                  },
                  {
                    label: "已标注属地 / 职级的案例",
                    value: `${stats?.enriched_cities ?? "—"} / ${stats?.enriched_ranks ?? "—"}`,
                    sub: "按 21 级职级表筛选",
                    action: null,
                  },
                ].map((row, idx) => (
                  <div
                    key={idx}
                    className="py-3 flex items-baseline justify-between gap-4"
                    style={{ borderColor: "var(--line)" }}
                  >
                    <div className="min-w-0">
                      <div className="text-[13px] font-semibold" style={{ color: "var(--ink)" }}>
                        {row.label}
                      </div>
                      <div className="text-[11.5px] mt-0.5" style={{ color: "var(--ink-3)" }}>
                        {row.sub}
                      </div>
                    </div>
                    <div className="flex items-center gap-2 shrink-0">
                      <span
                        className="font-mono text-[18px] font-bold tabular-nums"
                        style={{ color: "var(--ink)" }}
                      >
                        {typeof row.value === "number" ? row.value.toLocaleString() : row.value}
                      </span>
                      {row.action && (
                        <button
                          type="button"
                          onClick={row.action}
                          className="text-[11.5px] font-mono underline underline-offset-4"
                          style={{ color: "var(--accent)" }}
                        >
                          浏览
                        </button>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            </div>
          </section>

          {/* Curated 6-Scenario Swiss Briefing Index */}
          <section className="space-y-4">
            <div
              className="pt-4 flex items-baseline justify-between gap-4"
              style={{ borderTop: "1px solid var(--line-strong)" }}
            >
              <div>
                <span
                  className="font-mono text-[11px] font-bold tracking-[0.12em] uppercase mr-3"
                  style={{ color: "var(--accent)" }}
                >
                  SCENARIO INDEX
                </span>
                <span className="font-serif-display text-[17px] font-bold" style={{ color: "var(--ink)" }}>
                  典型业务场景直达（覆盖任务书全部 6 类路由）
                </span>
              </div>
              <span className="hidden sm:inline text-[12px]" style={{ color: "var(--ink-3)" }}>
                点击任意编号卡片立即生成结构化简报
              </span>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3.5">
              {briefingIndex(stats?.exampleNames).map((item) => (
                <button
                  key={item.num}
                  type="button"
                  disabled={streaming}
                  onClick={() => onSend(item.query)}
                  className="swiss-card group text-left p-4 rounded-[4px] flex flex-col justify-between gap-3 disabled:opacity-50"
                  style={{
                    background: "var(--surface)",
                    border: "1px solid var(--line)",
                  }}
                >
                  <div className="space-y-2.5">
                    <div className="flex items-center justify-between gap-2">
                      <span
                        className="font-mono text-[11px] font-semibold tracking-wider"
                        style={{ color: "var(--ink-3)" }}
                      >
                        {item.kicker}
                      </span>
                      <span
                        className="font-mono text-[12px] font-bold transition-colors duration-150 group-hover:text-[var(--accent)]"
                        style={{ color: "var(--ink-3)" }}
                      >
                        {item.num}
                      </span>
                    </div>

                    <h3
                      className="font-serif-display text-[16px] font-bold leading-snug"
                      style={{ color: "var(--ink)" }}
                    >
                      {item.title}
                    </h3>

                    <p className="text-[12.5px] leading-relaxed" style={{ color: "var(--ink-2)" }}>
                      {item.summary}
                    </p>
                  </div>

                  <div
                    className="pt-2.5 flex items-center justify-between text-[11.5px] font-mono"
                    style={{
                      borderTop: "1px solid var(--line)",
                      color: "var(--ink-3)",
                    }}
                  >
                    <span className="truncate pr-2">发起该场景检索</span>
                    <ArrowUpRight
                      size={14}
                      className="shrink-0 transition-transform duration-200 group-hover:translate-x-0.5 group-hover:-translate-y-0.5"
                      style={{ color: "var(--accent)" }}
                    />
                  </div>
                </button>
              ))}
            </div>
          </section>
        </div>
      </div>
    );
  }

  /* ==================== ACTIVE BRIEFING DOSSIER VIEW ==================== */
  return (
    <div className="h-full flex min-h-0 relative" style={{ background: "var(--bg)" }}>
      {/* Left 62%: Executive Brief Stream + Bottom Follow-up Bar */}
      <div className="flex-1 min-w-0 flex flex-col h-full relative">
        {/* Sub-toolbar */}
        <div
          className="h-11 shrink-0 px-5 sm:px-8 flex items-center justify-between gap-3"
          style={{
            background: "var(--bg)",
            borderBottom: "1px solid var(--line)",
          }}
        >
          <div className="flex items-center gap-2.5 min-w-0 text-[12px] font-mono" style={{ color: "var(--ink-3)" }}>
            <span style={{ color: "var(--accent)", fontWeight: 600 }}>
              DOSSIER · {briefs.length} 份简报
            </span>
            <span>/</span>
            <span className="truncate">支持多轮上下文追问 · 点击任意 CASE 标签右侧核验原档</span>
          </div>

          <button
            type="button"
            onClick={onToggleDossier}
            className="pressable h-7 px-2.5 rounded-[4px] text-[12px] font-medium inline-flex items-center gap-1.5 shrink-0"
            style={{
              background: dossierOpen ? "var(--accent-soft)" : "var(--surface)",
              border: `1px solid ${dossierOpen ? "var(--accent-line)" : "var(--line)"}`,
              color: dossierOpen ? "var(--accent)" : "var(--ink-2)",
            }}
          >
            {dossierOpen ? <PanelRightClose size={13.5} /> : <PanelRightOpen size={13.5} />}
            <span>档案与轨迹</span>
          </button>
        </div>

        {/* Scrollable Executive Brief Sheets */}
        <div
          ref={streamRef}
          onScroll={handleStreamScroll}
          className="flex-1 min-h-0 overflow-y-auto px-5 sm:px-10 py-8"
        >
          <div className="max-w-[780px] mx-auto space-y-10">
            {briefs.map((pair, bIdx) => {
              const msg = pair.assistant;
              const isSelected = msg && msg.id === activeBrief?.id;
              const diag = msg?.trace?.steps?.find((s) => s.step === "diagnose")?.detail;
              const intentInfo = diag?.intent
                ? INTENT_META[diag.intent] || INTENT_META.advise
                : null;
              const followUps =
                msg && !msg.streaming && !msg.error && bIdx === briefs.length - 1
                  ? buildFollowUps(msg)
                  : [];

              return (
                <article
                  key={pair.question.id || bIdx}
                  onClick={() => msg && onSelectBrief(msg.id)}
                  className="rounded-[6px] p-6 sm:p-8 transition-colors duration-200 animate-fade-up"
                  style={{
                    background: "var(--surface)",
                    border: `1px solid ${isSelected ? "var(--line-strong)" : "var(--line)"}`,
                    boxShadow: isSelected ? "var(--shadow-sm)" : "none",
                  }}
                >
                  {/* Editorial Brief Header (NOT a chat bubble!) */}
                  <header className="mb-5">
                    <div className="flex flex-wrap items-center justify-between gap-2 mb-2">
                      <div className="flex items-center gap-2.5">
                        <span
                          className="font-mono text-[11px] font-bold tracking-[0.12em] uppercase"
                          style={{ color: "var(--accent)" }}
                        >
                          BRIEF {String(pair.index).padStart(2, "0")}
                        </span>
                        {intentInfo && (
                          <span
                            className="font-mono text-[10.5px] px-2 py-0.5 rounded-[2px]"
                            style={{
                              background: "var(--bg-band)",
                              color: "var(--ink-2)",
                            }}
                          >
                            {intentInfo.code} · {intentInfo.label}
                          </span>
                        )}
                      </div>

                      {msg && (
                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            onSelectBrief(msg.id, true);
                          }}
                          className="font-mono text-[11px] underline underline-offset-4"
                          style={{ color: isSelected ? "var(--accent)" : "var(--ink-3)" }}
                        >
                          {isSelected ? "右侧已同步此简报" : "在右侧查看轨迹"}
                        </button>
                      )}
                    </div>

                    <h2
                      className="font-serif-display text-[20px] sm:text-[22px] font-bold leading-[1.35] tracking-[-0.015em]"
                      style={{ color: "var(--ink)" }}
                    >
                      {pair.question.text}
                    </h2>
                  </header>

                  {/* Minimalist 3-Stage Progress Rail */}
                  {msg && <LiveExecutionRail brief={msg} />}

                  {/* Filter / Boundary Notice Banner (if triggered by backend) */}
                  {msg?.boundaryNotice && (
                    <div
                      className="mb-4 px-3.5 py-2.5 rounded-[4px] text-[12.5px] leading-relaxed"
                      style={{
                        background: "var(--brass-soft)",
                        border: "1px solid var(--brass-line)",
                        color: "var(--brass)",
                      }}
                    >
                      <span className="font-mono font-bold mr-2">BOUNDARY</span>
                      <span>{msg.boundaryNotice}</span>
                    </div>
                  )}

                  {/* Body or Error */}
                  {msg?.error ? (
                    <div
                      className="rounded-[4px] p-4 text-[13.5px] flex items-start justify-between gap-4"
                      style={{
                        background: "var(--danger-soft)",
                        border: "1px solid var(--danger)",
                        color: "var(--danger)",
                      }}
                    >
                      <div>
                        <div className="font-semibold mb-1">检索服务暂未返回</div>
                        <div>{msg.text}</div>
                      </div>
                      {!streaming && (
                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            onSend(pair.question.text);
                          }}
                          className="pressable shrink-0 h-8 px-3 rounded-[4px] text-[12px] font-semibold inline-flex items-center gap-1.5"
                          style={{
                            background: "var(--surface)",
                            border: "1px solid var(--danger)",
                            color: "var(--danger)",
                          }}
                        >
                          <RefreshCw size={12.5} />
                          <span>重试</span>
                        </button>
                      )}
                    </div>
                  ) : msg ? (
                    <AnswerRenderer
                      text={msg.text}
                      streaming={Boolean(msg.streaming)}
                      highlightedCaseId={isSelected ? activeCaseId : null}
                      onCitationClick={(caseId) => {
                        onSelectBrief(msg.id, true);
                        onOpenCaseReader(caseId);
                      }}
                    />
                  ) : null}

                  {/* Brief Action Footer */}
                  {msg && !msg.streaming && msg.text && !msg.error && (
                    <footer
                      className="mt-6 pt-4 space-y-3"
                      style={{ borderTop: "1px solid var(--line)" }}
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex items-center gap-2">
                          <button
                            type="button"
                            onClick={(e) => {
                              e.stopPropagation();
                              handleCopy(
                                formatCoachingBrief(pair.question.text, msg.text, msg.trace),
                                `brief-${msg.id}`,
                                "已复制结构化备课简报"
                              );
                            }}
                            className="pressable h-7 px-2.5 rounded-[4px] text-[12px] font-medium inline-flex items-center gap-1.5"
                            style={{
                              background: "var(--bg-band)",
                              color: "var(--ink-2)",
                            }}
                          >
                            {copiedKey === `brief-${msg.id}` ? (
                              <Check size={12.5} style={{ color: "var(--ok)" }} />
                            ) : (
                              <FileText size={12.5} />
                            )}
                            <span>复制备课简报</span>
                          </button>

                          <button
                            type="button"
                            onClick={(e) => {
                              e.stopPropagation();
                              handleCopy(msg.text, `md-${msg.id}`, "已复制 Markdown 原文");
                            }}
                            className="pressable h-7 px-2.5 rounded-[4px] text-[12px] font-medium inline-flex items-center gap-1.5"
                            style={{
                              background: "transparent",
                              border: "1px solid var(--line)",
                              color: "var(--ink-2)",
                            }}
                          >
                            {copiedKey === `md-${msg.id}` ? (
                              <Check size={12.5} style={{ color: "var(--ok)" }} />
                            ) : (
                              <Copy size={12.5} />
                            )}
                            <span>复制全文</span>
                          </button>
                        </div>

                        <span className="font-mono text-[11.5px]" style={{ color: "var(--ink-3)" }}>
                          {msg.text.length} 字 · {extractCitations(msg.text).length} 处出处
                        </span>
                      </div>

                      {followUps.length > 0 && (
                        <div className="flex flex-wrap items-center gap-2 pt-1">
                          <span
                            className="font-mono text-[11px] uppercase"
                            style={{ color: "var(--ink-3)" }}
                          >
                            追问
                          </span>
                          {followUps.map((q, fi) => (
                            <button
                              key={fi}
                              type="button"
                              disabled={streaming}
                              onClick={(e) => {
                                e.stopPropagation();
                                pinnedRef.current = true;
                                onSend(q);
                              }}
                              className="pressable text-left text-[12px] px-2.5 py-1 rounded-[3px] disabled:opacity-45"
                              style={{
                                background: "var(--bg)",
                                border: "1px solid var(--line-strong)",
                                color: "var(--ink-2)",
                              }}
                              onMouseEnter={(e) => {
                                e.currentTarget.style.borderColor = "var(--accent-line)";
                                e.currentTarget.style.color = "var(--accent)";
                              }}
                              onMouseLeave={(e) => {
                                e.currentTarget.style.borderColor = "var(--line-strong)";
                                e.currentTarget.style.color = "var(--ink-2)";
                              }}
                            >
                              {q}
                            </button>
                          ))}
                        </div>
                      )}
                    </footer>
                  )}
                </article>
              );
            })}
          </div>
        </div>

        {/* Floating Scroll-to-Bottom Button (pinned to bottom-right so it never obscures reading prose) */}
        {showScrollBtn && (
          <button
            type="button"
            onClick={() => {
              pinnedRef.current = true;
              streamRef.current?.scrollTo({
                top: streamRef.current.scrollHeight,
                behavior: "smooth",
              });
              setShowScrollBtn(false);
            }}
            className="pressable absolute bottom-[84px] right-7 z-20 h-8 px-3 rounded-[4px] text-[12px] font-semibold inline-flex items-center gap-1.5"
            style={{
              background: "var(--ink)",
              border: "1px solid var(--ink)",
              color: "var(--surface)",
              boxShadow: "var(--shadow-md)",
            }}
          >
            <ArrowDown size={13} />
            <span>回到底部</span>
          </button>
        )}

        {/* Sleek Pinned Follow-up Command Bar */}
        <div
          className="shrink-0 px-5 sm:px-10 py-3.5"
          style={{
            background: "var(--surface)",
            borderTop: "1px solid var(--line)",
          }}
        >
          <form onSubmit={handleSubmit} className="max-w-[780px] mx-auto">
            <div
              className="rounded-[4px] px-3.5 py-2 flex items-end gap-3 transition-all duration-150"
              style={{
                background: "var(--bg)",
                border: "1px solid var(--line-strong)",
              }}
              onFocus={(e) => {
                e.currentTarget.style.borderColor = "var(--accent)";
                e.currentTarget.style.boxShadow = "0 0 0 2px var(--accent-soft)";
              }}
              onBlur={(e) => {
                if (!e.currentTarget.contains(e.relatedTarget)) {
                  e.currentTarget.style.borderColor = "var(--line-strong)";
                  e.currentTarget.style.boxShadow = "none";
                }
              }}
            >
              <textarea
                ref={followInputRef}
                rows={1}
                value={draftInput}
                onChange={(e) => onDraftChange(e.target.value)}
                onKeyDown={handleKeyDown}
                disabled={streaming}
                placeholder="继续追问本案细节，或发起新的案例 / 人物 / 物料检索（Enter 发送）..."
                className="flex-1 bg-transparent border-0 resize-none outline-none text-[14px] leading-[1.55] py-1 max-h-[128px]"
                style={{ color: "var(--ink)" }}
              />
              <button
                type="submit"
                disabled={streaming || !draftInput.trim()}
                className="pressable h-8 px-3.5 rounded-[4px] text-[12.5px] font-semibold inline-flex items-center gap-1.5 shrink-0 disabled:opacity-40"
                style={{
                  background: "var(--accent)",
                  color: "var(--surface)",
                }}
              >
                <span>{streaming ? "生成中" : "发送"}</span>
                {!streaming && <ArrowRight size={13.5} />}
              </button>
            </div>
          </form>
        </div>
      </div>

      {/* Right 38%: Evidence & Trace Dossier (Desktop) */}
      <div
        className="hidden lg:block h-full shrink-0 overflow-hidden transition-[width,opacity] duration-250"
        style={{
          width: dossierOpen ? 420 : 0,
          opacity: dossierOpen ? 1 : 0,
          transitionTimingFunction: "var(--ease-out-expo)",
        }}
      >
        <div className="w-[420px] h-full">
          <EvidenceDossier
            brief={activeBrief}
            activeTab={dossierTab}
            onTabChange={onDossierTabChange}
            activeCaseId={activeCaseId}
            onSelectCaseId={onOpenCaseReader}
            onQuickAsk={(q) => {
              if (!streaming) onSend(q);
            }}
          />
        </div>
      </div>

      {/* Tablet / Narrow Screen Slide-Over Dossier */}
      {dossierOpen && (
        <div
          className="lg:hidden fixed inset-0 z-40 flex justify-end animate-fade-in"
          style={{
            background: "oklch(0.14 0.01 240 / 0.36)",
            backdropFilter: "blur(2px)",
          }}
          onClick={onToggleDossier}
        >
          <div
            onClick={(e) => e.stopPropagation()}
            className="w-full max-w-[420px] h-full animate-drawer-in"
            style={{ boxShadow: "var(--shadow-drawer)" }}
          >
            <EvidenceDossier
              brief={activeBrief}
              activeTab={dossierTab}
              onTabChange={onDossierTabChange}
              activeCaseId={activeCaseId}
              onSelectCaseId={onOpenCaseReader}
              onQuickAsk={(q) => {
                onToggleDossier();
                if (!streaming) onSend(q);
              }}
            />
          </div>
        </div>
      )}
    </div>
  );
}
