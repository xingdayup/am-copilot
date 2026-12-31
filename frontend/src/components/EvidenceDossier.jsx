import { useEffect, useMemo, useState } from "react";
import {
  AlertTriangle,
  BookOpen,
  Check,
  ChevronDown,
  ChevronRight,
  Code2,
  Copy,
  Download,
  ExternalLink,
  FileText,
  Image as ImageIcon,
  X,
} from "lucide-react";
import { fetchCaseDetail } from "../api";
import { DOC_TYPE_LABELS, INTENT_META, STRATEGY_LABELS } from "../data/presets";
import { extractCitations, sourceQuotes } from "../utils/parseAnswer";
import CaseTextView from "./CaseTextView";
import CaseMediaGallery from "./CaseMediaGallery";

const FILTER_LABELS = {
  city: "指定属地",
  people: "指定人物",
  case_ids: "指定档案",
  cross_source: "跨库查找",
  internal_only: "仅查内部库",
  person_name: "指定领导人",
  topic: "检索主题",
  compare: "对比对象",
  city_tier: "城市级别",
  rank: "职级条件",
  is_live_activity: "实时活动标记",
};

function formatFilterVal(val) {
  if (typeof val === "boolean") return val ? "是（需提示边界）" : "否";
  if (Array.isArray(val)) return val.join(" / ");
  if (val && typeof val === "object") return JSON.stringify(val);
  return String(val ?? "");
}

export default function EvidenceDossier({
  brief,
  activeTab,
  onTabChange,
  activeCaseId,
  onSelectCaseId,
  onQuickAsk,
  onClose,
}) {
  const [caseDetail, setCaseDetail] = useState(null);
  const [caseLoading, setCaseLoading] = useState(false);
  const [caseError, setCaseError] = useState("");
  const [showFullText, setShowFullText] = useState(false);
  const [showRawJson, setShowRawJson] = useState(false);
  const [copiedQuote, setCopiedQuote] = useState(false);

  const trace = brief?.trace || null;
  const steps = trace?.steps || [];
  const diagnoseStep = steps.find((s) => s.step === "diagnose");
  const retrieveStep = steps.find((s) => s.step === "retrieve");
  const generateStep = steps.find((s) => s.step === "generate");

  const citations = useMemo(() => extractCitations(brief?.text || ""), [brief?.text]);
  const materials = brief?.materials || [];
  const caseMeta = brief?.caseMeta || [];

  useEffect(() => {
    if (!activeCaseId) {
      setCaseDetail(null);
      setCaseError("");
      return;
    }
    let cancelled = false;
    setCaseLoading(true);
    setCaseError("");
    setShowFullText(false);
    fetchCaseDetail(activeCaseId)
      .then((data) => {
        if (!cancelled) setCaseDetail(data);
      })
      .catch((err) => {
        if (!cancelled) {
          setCaseDetail(null);
          setCaseError(err?.message || "无法读取案例原档");
        }
      })
      .finally(() => {
        if (!cancelled) setCaseLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [activeCaseId]);

  const diagnosis = diagnoseStep?.detail || null;
  const intentInfo = diagnosis?.intent ? INTENT_META[diagnosis.intent] || INTENT_META.advise : null;

  const hardFilterEntries = useMemo(() => {
    const hf = diagnosis?.hard_filters;
    if (!hf || typeof hf !== "object") return [];
    return Object.entries(hf).filter(([, v]) => {
      if (v === null || v === undefined || v === "" || v === false) return false;
      if (Array.isArray(v) && v.length === 0) return false;
      return true;
    });
  }, [diagnosis]);

  const tabs = [
    {
      id: "sources",
      label: materials.length ? (citations.length ? "引用资料" : "引用物料") : "引用详情",
      badge: citations.length + materials.length,
    },
    { id: "reader", label: "案例原文" },
    { id: "trace", label: "检索轨迹" },
  ];

  const activeQuotes = activeCaseId ? sourceQuotes(brief, activeCaseId) : [];

  async function handleCopyQuote() {
    const quoteStr = activeQuotes.map((q) => q.evidence_quote).join("\n\n");
    if (!quoteStr) return;
    try {
      await navigator.clipboard.writeText(quoteStr);
      setCopiedQuote(true);
      setTimeout(() => setCopiedQuote(false), 1600);
    } catch {
      // ignore
    }
  }

  return (
    <aside className="inspector-main" aria-label="检索与引用">
      <div className="inspector-tabs" role="tablist" aria-label="参考资料类型">
        {tabs.map((tab) => (
          <button
            key={tab.id}
            type="button"
            role="tab"
            aria-selected={activeTab === tab.id}
            onClick={() => onTabChange(tab.id)}
          >
            <span>{tab.label}</span>
            {!!tab.badge && <em className="tab-badge">{tab.badge}</em>}
          </button>
        ))}
        <button
          type="button"
          className="inspector-unpin"
          onClick={onClose}
          aria-label="收起面板"
          title="收起面板"
        >
          <X size={15} />
        </button>
      </div>

      <div key={activeTab + activeCaseId} className="inspector-body" role="tabpanel">
        {/* TAB 1: CASE READER */}
        {activeTab === "reader" && (
          <div className="animate-fade-in">
            {!activeCaseId ? (
              <div className="space-y-4">
                <p className="text-[13.5px]" style={{ color: "var(--ink-3)" }}>
                  {citations.length ? "选择一篇引用案例查看完整原档。" : "本次回答没有引用案例。"}
                </p>
                {citations.length > 0 && (
                  <div className="reference-list">
                    {citations.map((c, idx) => {
                      const meta = caseMeta.find((m) => m.case_id === c.caseId);
                      return (
                        <button
                          key={c.caseId}
                          type="button"
                          onClick={() => onSelectCaseId(c.caseId)}
                          className="reference-card"
                        >
                          <span className="reference-heading">
                            <span className="reference-number">{idx + 1}</span>
                            <strong>{meta?.title || c.leader || c.caseId}</strong>
                            <ChevronRight size={14} />
                          </span>
                          <span className="reference-sub">
                            {[c.leader || meta?.leader, meta?.city, meta?.rank_current, c.caseId]
                              .filter(Boolean)
                              .join(" · ")}
                          </span>
                        </button>
                      );
                    })}
                  </div>
                )}
              </div>
            ) : caseLoading ? (
              <div className="space-y-4 py-2">
                <div className="flex items-center gap-2 text-[13px]" style={{ color: "var(--accent)" }}>
                  <span className="am-spinner" aria-hidden="true">
                    <i />
                    <i />
                    <i />
                  </span>
                  <span>正在调阅 {activeCaseId} 原档…</span>
                </div>
                <div className="space-y-2.5 pt-2">
                  <div className="h-4 w-3/4 rounded-md" style={{ background: "var(--bg-band)" }} />
                  <div className="h-3 w-1/2 rounded-md" style={{ background: "var(--bg-band)" }} />
                  <div className="h-24 w-full rounded-xl mt-3" style={{ background: "var(--bg-band)" }} />
                </div>
              </div>
            ) : caseError ? (
              <div
                className="rounded-xl p-4 text-[13px]"
                style={{
                  background: "var(--danger-soft)",
                  border: "1px solid var(--danger)",
                  color: "var(--danger)",
                }}
              >
                {caseError}
              </div>
            ) : caseDetail ? (
              <div className="space-y-5 animate-fade-up">
                {/* Header */}
                <div className="space-y-2.5 pb-4" style={{ borderBottom: "1px solid var(--line)" }}>
                  <div className="flex items-center justify-between gap-2 flex-wrap">
                    <span className="text-[12px] font-mono" style={{ color: "var(--ink-3)" }}>
                      {caseDetail.id} · {DOC_TYPE_LABELS[caseDetail.doc_type] || caseDetail.doc_type}
                    </span>
                    <span
                      className="text-[11.5px] px-2.5 py-0.5 rounded-full font-medium"
                      style={{
                        background: caseDetail.has_full_text ? "var(--accent-soft)" : "var(--warn)",
                        color: caseDetail.has_full_text ? "var(--accent-hover)" : "var(--warn-ink)",
                      }}
                    >
                      {caseDetail.has_full_text ? "含正文" : "仅简介"}
                    </span>
                  </div>

                  <h4
                    className="text-[17px] font-bold leading-snug"
                    style={{ color: "var(--ink)" }}
                  >
                    {caseDetail.title || "未命名案例"}
                  </h4>

                  <dl className="inspector-meta">
                    <dt>领导人</dt>
                    <dd>{caseDetail.leader || "未标注"}</dd>
                    <dt>属地</dt>
                    <dd>
                      {caseDetail.city || "未标注"}
                      {caseDetail.city_tier ? ` · ${caseDetail.city_tier}` : ""}
                    </dd>
                    <dt>职级</dt>
                    <dd>{caseDetail.rank_current || "未标注"}</dd>
                    <dt>完整度</dt>
                    <dd>{caseDetail.has_full_text ? "完整正文档案" : "仅简介档案"}</dd>
                  </dl>
                </div>

                {/* Matched Quotes */}
                {activeQuotes.length > 0 && (
                  <div className="space-y-2.5">
                    <div className="flex items-center justify-between">
                      <span className="text-[13px] font-bold" style={{ color: "var(--ink)" }}>
                        命中原文
                      </span>
                      <button
                        type="button"
                        onClick={handleCopyQuote}
                        className="inline-flex items-center gap-1.5 text-[12px] px-2.5 py-1 rounded-full pressable"
                        style={{
                          border: "1px solid var(--line-strong)",
                          background: "var(--surface)",
                          color: copiedQuote ? "var(--ok)" : "var(--ink-2)",
                        }}
                      >
                        {copiedQuote ? <Check size={12.5} /> : <Copy size={12.5} />}
                        <span>{copiedQuote ? "已复制" : "复制引用"}</span>
                      </button>
                    </div>
                    {activeQuotes.map((q, i) => (
                      <div key={i} className="reader-quote">
                        <strong>{q.field === "content" ? "正文摘录" : "简介摘录"}</strong>
                        <p>{q.evidence_quote}</p>
                      </div>
                    ))}
                  </div>
                )}

                {/* Extracted Structured Experiences */}
                {caseDetail.experiences?.length > 0 && (
                  <div className="space-y-2.5">
                    <div className="text-[12.5px] font-bold" style={{ color: "var(--ink)" }}>
                      归纳经验与原文摘录 ({caseDetail.experiences.length})
                    </div>
                    <div className="space-y-2.5">
                      {caseDetail.experiences.map((exp) => (
                        <div
                          key={exp.id}
                          className="rounded-xl p-3.5 space-y-1.5 text-[13px]"
                          style={{
                            background: "var(--bg)",
                            border: "1px solid var(--line)",
                          }}
                        >
                          <div className="flex items-center justify-between gap-2">
                            <span className="font-semibold text-[13px]" style={{ color: "var(--ink)" }}>
                              {exp.problem}
                            </span>
                            <span
                              className="text-[11px] px-2 py-0.5 rounded-full shrink-0 font-medium"
                              style={{
                                background: "var(--accent-soft)",
                                color: "var(--accent-hover)",
                              }}
                            >
                              {exp.perspective}
                            </span>
                          </div>
                          <p className="leading-relaxed" style={{ color: "var(--ink-2)" }}>
                            {exp.insight}
                          </p>
                          {exp.evidence_quote && exp.insight !== exp.evidence_quote && (
                            <div
                              className="text-[12px] px-3 py-2 rounded-lg"
                              style={{
                                background: "var(--surface)",
                                border: "1px solid var(--line)",
                                color: "var(--ink-3)",
                              }}
                            >
                              原句：“{exp.evidence_quote}”
                            </div>
                          )}
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {caseDetail.media?.length > 0 && (
                  <CaseMediaGallery items={caseDetail.media} compact />
                )}

                {/* Original Text Preview / Full Toggle */}
                <div className="space-y-2">
                  <div className="flex items-center justify-between">
                    <span className="text-[12.5px] font-bold" style={{ color: "var(--ink)" }}>
                      原始档案内容
                    </span>
                    {(caseDetail.content || "").length > 600 && (
                      <button
                        type="button"
                        onClick={() => setShowFullText((v) => !v)}
                        className="text-[12px] font-semibold"
                        style={{ color: "var(--accent)" }}
                      >
                        {showFullText ? "收起全文" : `展开全文 (${caseDetail.content.length} 字)`}
                      </button>
                    )}
                  </div>
                  <div
                    className="rounded-xl p-3.5"
                    style={{
                      background: "var(--bg)",
                      border: "1px solid var(--line)",
                    }}
                  >
                    {caseDetail.intro && caseDetail.content && (
                      <details className="mb-3 text-xs">
                        <summary className="cursor-pointer font-medium" style={{ color: "var(--accent)" }}>
                          查看案例简介
                        </summary>
                        <div className="pt-2">
                          <CaseTextView content={caseDetail.intro} />
                        </div>
                      </details>
                    )}
                    <CaseTextView
                      content={
                        showFullText
                          ? caseDetail.content || caseDetail.intro || ""
                          : (caseDetail.content || caseDetail.intro || "").slice(0, 800) +
                            ((caseDetail.content || "").length > 800 ? "\n..." : "")
                      }
                    />
                  </div>
                </div>
              </div>
            ) : null}
          </div>
        )}

        {/* TAB 2: SOURCES & MATERIALS */}
        {activeTab === "sources" && (
          <div className="space-y-5 animate-fade-in">
            {citations.length > 0 && (
              <div className="reference-list">
                {citations.map((item, index) => {
                  const meta = caseMeta.find((m) => m.case_id === item.caseId);
                  const quotes = sourceQuotes(brief, item.caseId);
                  return (
                    <div
                      className={`source-card${activeCaseId === item.caseId ? " active" : ""}`}
                      key={item.caseId}
                    >
                      <button
                        type="button"
                        className="source-card-head"
                        onClick={() => onSelectCaseId(item.caseId)}
                      >
                        <span className="reference-number">{index + 1}</span>
                        <div className="min-w-0 flex-1 text-left">
                          <div className="source-card-title">
                            {meta?.title || item.leader || item.caseId}
                          </div>
                          <div className="source-meta">
                            {[
                              item.leader || meta?.leader,
                              meta?.city,
                              meta?.rank_current,
                              meta && !meta.has_full_text && "仅简介",
                            ]
                              .filter(Boolean)
                              .join(" · ")}
                          </div>
                        </div>
                        <ChevronRight size={15} className="shrink-0 opacity-60" />
                      </button>

                      {quotes.map((q, i) => (
                        <details key={i} className="source-quote-details">
                          <summary>
                            <span>
                              {q.field === "intro" ? "简介" : "正文"}摘录
                              {quotes.length > 1 ? ` ${i + 1}` : ""}
                            </span>
                            <ChevronDown size={15} />
                          </summary>
                          <p>{q.evidence_quote}</p>
                        </details>
                      ))}

                      <div className="source-card-foot">
                        <span>{item.caseId}</span>
                        <button type="button" onClick={() => onSelectCaseId(item.caseId)}>
                          查看原文 →
                        </button>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}

            {!citations.length && !materials.length && (
              <div className="no-source">
                <BookOpen size={24} />
                <span>{brief?.streaming ? "正在整理相关资料…" : "本次回答没有引用资料"}</span>
                {!brief?.streaming && (
                  <button type="button" onClick={() => onTabChange("trace")}>
                    查看检索轨迹
                  </button>
                )}
              </div>
            )}

            {materials.length > 0 && (
              <div className="space-y-2.5 pt-4" style={{ borderTop: "1px solid var(--line)" }}>
                <div className="text-[12.5px] font-bold" style={{ color: "var(--ink)" }}>
                  官方物料库 ({materials.length})
                </div>
                <div className="space-y-2.5">
                  {materials.map((m, idx) => {
                    const isPoster = m.kind === "poster";
                    return (
                      <div
                        key={m.id || idx}
                        className="rounded-xl p-3.5 space-y-2"
                        style={{
                          background: "var(--bg)",
                          border: "1px solid var(--line)",
                        }}
                      >
                        <div className="flex items-start justify-between gap-2">
                          <div className="text-[13.5px] font-semibold leading-snug" style={{ color: "var(--accent)" }}>
                            {m.material_title}
                          </div>
                          <span className="am-page-tag uppercase font-mono shrink-0" style={{ fontSize: "10px" }}>
                            {isPoster ? "海报" : (m.ext || "DOC")}
                          </span>
                        </div>
                        {isPoster && m.thumb_url && (
                          <a href={m.full_url || m.thumb_url} target="_blank" rel="noreferrer" className="block">
                            <img
                              src={m.thumb_url}
                              alt={m.material_title}
                              className="w-full max-h-40 object-cover object-top rounded-lg"
                              style={{ border: "1px solid var(--line)" }}
                            />
                          </a>
                        )}
                        {m.snippet && (
                          <p
                            className="text-[12.5px] leading-relaxed line-clamp-3"
                            style={{ color: "var(--ink-2)" }}
                          >
                            {m.snippet}
                          </p>
                        )}
                        <div
                          className="flex items-center justify-between gap-2 pt-1 text-[11.5px]"
                          style={{ color: "var(--ink-3)" }}
                        >
                          <span className="inline-flex items-center gap-1 truncate">
                            {isPoster ? <ImageIcon size={11.5} /> : <FileText size={11.5} />}
                            {isPoster
                              ? `${m.width || 0}×${m.height || 0}${m.is_long_image ? " · 竖版长图" : ""}`
                              : m.matched_locators?.length
                                ? `命中 ${m.hit_count || m.matched_locators.length} 处 · ${m.matched_locators.slice(0, 2).join(" / ")}`
                                : "官方完整文件"}
                          </span>
                          {isPoster && m.full_url ? (
                            <a
                              href={m.full_url}
                              target="_blank"
                              rel="noreferrer"
                              className="inline-flex items-center gap-1 font-semibold shrink-0"
                              style={{ color: "var(--accent)" }}
                            >
                              <ExternalLink size={11.5} />
                              <span>看原图</span>
                            </a>
                          ) : m.download_url ? (
                            <a
                              href={m.download_url}
                              download
                              className="inline-flex items-center gap-1 font-semibold shrink-0"
                              style={{ color: "var(--accent)" }}
                            >
                              <Download size={11.5} />
                              <span>下载原件</span>
                            </a>
                          ) : null}
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>
            )}
          </div>
        )}

        {/* TAB 3: TRACE AUDIT TRAIL */}
        {activeTab === "trace" && (
          <div className="space-y-4 animate-fade-in">
            {steps.length === 0 ? (
              <div className="py-10 text-center text-[13px]" style={{ color: "var(--ink-3)" }}>
                发起检索后，此处将记录每一步意图诊断、检索路由与生成统计。
              </div>
            ) : (
              <>
                <div
                  className="grid grid-cols-3 divide-x rounded-xl overflow-hidden"
                  style={{
                    background: "var(--bg)",
                    border: "1px solid var(--line)",
                  }}
                >
                  <div className="p-2.5">
                    <div className="text-[11px]" style={{ color: "var(--ink-3)" }}>
                      意图识别
                    </div>
                    <div
                      className="text-[13px] font-semibold mt-0.5 truncate"
                      style={{ color: "var(--accent-hover)" }}
                    >
                      {intentInfo?.label || "…"}
                    </div>
                  </div>
                  <div className="p-2.5" style={{ borderColor: "var(--line)" }}>
                    <div className="text-[11px]" style={{ color: "var(--ink-3)" }}>
                      检索命中
                    </div>
                    <div
                      className="font-mono text-[13px] font-semibold mt-0.5"
                      style={{ color: "var(--ink)" }}
                    >
                      {retrieveStep ? `${retrieveStep.detail?.count ?? 0} 条` : "…"}
                    </div>
                  </div>
                  <div className="p-2.5" style={{ borderColor: "var(--line)" }}>
                    <div className="text-[11px]" style={{ color: "var(--ink-3)" }}>
                      耗时
                    </div>
                    <div
                      className="font-mono text-[13px] font-semibold mt-0.5"
                      style={{ color: "var(--ink)" }}
                    >
                      {generateStep?.detail?.elapsed
                        ? `${generateStep.detail.elapsed}s`
                        : brief?.finishedAt && brief?.startedAt
                          ? `${((brief.finishedAt - brief.startedAt) / 1000).toFixed(1)}s`
                          : "运行中"}
                    </div>
                  </div>
                </div>

                {/* Step 01 */}
                <div
                  className="rounded-xl p-3.5 space-y-2.5"
                  style={{ background: "var(--bg)", border: "1px solid var(--line)" }}
                >
                  <div className="flex items-center justify-between">
                    <span className="text-[12.5px] font-bold" style={{ color: "var(--accent)" }}>
                      01 · 意图诊断与条件解析
                    </span>
                    {diagnoseStep && <Check size={14} style={{ color: "var(--ok)" }} />}
                  </div>

                  {intentInfo && (
                    <p className="text-[12.5px]" style={{ color: "var(--ink-2)" }}>
                      {intentInfo.desc}
                    </p>
                  )}

                  {diagnosis?.terms?.map(({ term, mode, meaning }) => (
                    <div key={term} className="text-[12px] leading-relaxed" style={{ color: "var(--ink-2)" }}>
                      <strong style={{ color: "var(--ink)" }}>{term}</strong> ·{" "}
                      {mode === "expand" ? "同时检索" : "术语说明"}　{meaning}
                    </div>
                  ))}
                  {diagnosis?.fallback && (
                    <p className="text-xs" style={{ color: "var(--ink-3)" }}>
                      模型暂不可用，已按本地规则识别意图。
                    </p>
                  )}
                  {diagnosis?.core_problems?.length > 0 && (
                    <div className="space-y-1.5 pt-1">
                      <div className="text-[11.5px] font-semibold" style={{ color: "var(--ink-3)" }}>
                        拆解焦点（点击追问）：
                      </div>
                      <div className="flex flex-wrap gap-1.5">
                        {diagnosis.core_problems.map((p, i) => (
                          <button
                            key={i}
                            type="button"
                            onClick={() => onQuickAsk?.(`请详细展开「${p}」的落地辅导步骤`)}
                            className="pressable text-left text-[12px] px-2.5 py-1 rounded-full"
                            style={{
                              background: "var(--accent-soft)",
                              border: "1px solid var(--accent-line)",
                              color: "var(--accent-hover)",
                            }}
                          >
                            {p}
                          </button>
                        ))}
                      </div>
                    </div>
                  )}

                  {hardFilterEntries.length > 0 && (
                    <div className="space-y-1 pt-1">
                      {hardFilterEntries.map(([k, v]) => (
                        <div
                          key={k}
                          className="flex items-center justify-between text-[12px] px-2.5 py-1.5 rounded-lg"
                          style={{ background: "var(--surface)", border: "1px solid var(--line)" }}
                        >
                          <span style={{ color: "var(--ink-3)" }}>{FILTER_LABELS[k] || k}</span>
                          <span className="font-medium" style={{ color: "var(--ink)" }}>
                            {formatFilterVal(v)}
                          </span>
                        </div>
                      ))}
                    </div>
                  )}
                </div>

                {/* Step 02 */}
                {retrieveStep && (
                  <div
                    className="rounded-xl p-3.5 space-y-2"
                    style={{ background: "var(--bg)", border: "1px solid var(--line)" }}
                  >
                    <div className="flex items-center justify-between">
                      <span className="text-[12.5px] font-bold" style={{ color: "var(--accent)" }}>
                        02 · 检索路由与证据筛查
                      </span>
                      <Check size={14} style={{ color: "var(--ok)" }} />
                    </div>

                    <div className="text-[12.5px] space-y-1" style={{ color: "var(--ink-2)" }}>
                      <div className="flex justify-between">
                        <span style={{ color: "var(--ink-3)" }}>检索策略</span>
                        <span className="font-medium" style={{ color: "var(--ink)" }}>
                          {STRATEGY_LABELS[retrieveStep.detail?.strategy] ||
                            retrieveStep.detail?.strategy ||
                            "混合检索"}
                        </span>
                      </div>
                      <div className="flex justify-between">
                        <span style={{ color: "var(--ink-3)" }}>入选经验 / 关联物料</span>
                        <span className="font-mono" style={{ color: "var(--ink)" }}>
                          {retrieveStep.detail?.selected ?? retrieveStep.detail?.count ?? 0} 条 ·{" "}
                          {retrieveStep.detail?.materials ?? 0} 份
                        </span>
                      </div>
                      {retrieveStep.detail?.filter_mode && retrieveStep.detail.filter_mode !== "none" && (
                        <div className="flex justify-between">
                          <span style={{ color: "var(--ink-3)" }}>硬条件过滤</span>
                          <span
                            className="text-[12px] font-medium"
                            style={{
                              color:
                                retrieveStep.detail.filter_mode === "strict"
                                  ? "var(--ok)"
                                  : retrieveStep.detail.filter_mode === "relaxed"
                                    ? "var(--accent)"
                                    : "var(--ink-3)",
                            }}
                          >
                            {retrieveStep.detail.filter_mode === "strict"
                              ? "严格命中"
                              : retrieveStep.detail.filter_mode === "relaxed"
                                ? "已透明软降级"
                                : "无严格匹配"}
                          </span>
                        </div>
                      )}
                    </div>

                    {retrieveStep.detail?.calls?.map((call, idx) => (
                      <details key={idx} className="text-[12px] pt-1.5">
                        <summary className="cursor-pointer font-medium" style={{ color: "var(--ink-2)" }}>
                          {{
                            lookup_leader_cases: "按人物查档",
                            search_cases: "检索案例",
                            get_case_detail: "读取案例详情",
                            web_search: "查找公开行业参考",
                            search_material_library: "检索官方物料库",
                          }[call.tool] || call.tool}
                          {call.reranked ? "（已精排）" : ""}
                          {call.error ? " · 调用失败" : ` · ${call.result?.length ?? 0} 条`}
                        </summary>
                        <pre className="text-[11px] whitespace-pre-wrap break-all pt-2" style={{ color: "var(--ink-3)" }}>
                          {JSON.stringify(call, null, 2)}
                        </pre>
                      </details>
                    ))}
                    {retrieveStep.detail?.stop && (
                      <p className="text-xs pt-1" style={{ color: "var(--ink-2)" }}>
                        停止原因：
                        {
                          {
                            evidence_ready: "已取得可核对的资料",
                            clarification: "等待补充条件",
                            no_match: "未找到直接匹配",
                            no_live_source: "没有实时活动接口",
                            partial_match: "仅部分对象有资料",
                            tool_failure: "工具调用失败",
                          }[retrieveStep.detail.stop]
                        }
                      </p>
                    )}
                    {retrieveStep.detail?.degraded_bm25 && (
                      <div
                        className="text-[12px] px-2.5 py-2 rounded-lg flex items-center gap-1.5"
                        style={{
                          background: "var(--warn)",
                          color: "var(--warn-ink)",
                        }}
                      >
                        <AlertTriangle size={13} />
                        <span>向量服务不可用，已按原文关键词与主题检索</span>
                      </div>
                    )}
                  </div>
                )}

                {/* Step 03 */}
                {generateStep && (
                  <div
                    className="rounded-xl p-3.5 flex items-center justify-between"
                    style={{ background: "var(--bg)", border: "1px solid var(--line)" }}
                  >
                    <div>
                      <div className="text-[12.5px] font-bold" style={{ color: "var(--accent)" }}>
                        03 · 生成回答
                      </div>
                      <div className="font-mono text-[11.5px] mt-1" style={{ color: "var(--ink-3)" }}>
                        {generateStep.detail?.mode === "extractive" ? "本地提炼 · " : ""}
                        输出 {generateStep.detail?.length || 0} 字 · {citations.length} 处出处标注
                      </div>
                    </div>
                    <Check size={14} style={{ color: "var(--ok)" }} />
                  </div>
                )}

                {/* Raw JSON Audit Toggle */}
                <div
                  className="rounded-xl overflow-hidden"
                  style={{ border: "1px solid var(--line)", background: "var(--bg)" }}
                >
                  <button
                    type="button"
                    onClick={() => setShowRawJson((v) => !v)}
                    className="w-full px-3.5 py-2.5 flex items-center justify-between text-[12px] font-mono"
                    style={{ color: "var(--ink-2)" }}
                  >
                    <span className="inline-flex items-center gap-1.5">
                      <Code2 size={13} />
                      <span>RAW TRACE JSON</span>
                    </span>
                    {showRawJson ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
                  </button>
                  {showRawJson && (
                    <pre
                      className="p-3.5 text-[11px] leading-relaxed font-mono overflow-x-auto whitespace-pre-wrap break-words"
                      style={{
                        borderTop: "1px solid var(--line)",
                        color: "var(--ink-2)",
                      }}
                    >
                      {JSON.stringify(trace, null, 2)}
                    </pre>
                  )}
                </div>
              </>
            )}
          </div>
        )}
      </div>
    </aside>
  );
}
