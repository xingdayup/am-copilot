import AttachmentLink from "./AttachmentLink";
import { useEffect, useMemo, useState } from "react";
import {
  AlertTriangle,
  BookOpen,
  Check,
  ChevronDown,
  ChevronRight,
  Code2,
  ExternalLink,
  FileText,
  MapPin,
  Award,
  Paperclip,
  PanelRightClose,
  X,
  User,
} from "lucide-react";
import { fetchCaseDetail } from "../api";
import { DOC_TYPE_LABELS, INTENT_META, STRATEGY_LABELS } from "../data/presets";
import { extractCitations, sourceQuotes } from "../utils/parseAnswer";
import CaseTextView from "./CaseTextView";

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

  const trace = brief?.trace || null;
  const steps = trace?.steps || [];
  const diagnoseStep = steps.find((s) => s.step === "diagnose");
  const retrieveStep = steps.find((s) => s.step === "retrieve");
  const generateStep = steps.find((s) => s.step === "generate");

  const citations = useMemo(() => extractCitations(brief?.text || ""), [brief?.text]);
  const materials = brief?.materials || [];
  const caseMeta = brief?.caseMeta || [];

  // Auto-load real case detail whenever activeCaseId changes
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
      label: materials.length ? (citations.length ? "引用资料" : "引用物料") : "引用案例",
      badge: citations.length + materials.length,
    },
    { id: "reader", label: "案例原文" },
    { id: "trace", label: "检索过程" },
  ];

  return (
    <aside aria-label="参考资料">
      <div className="dossier-heading">
        <h2>参考资料</h2>
        <button onClick={onClose} aria-label="收起侧栏" title="收起侧栏 (Esc)">
          <PanelRightClose size={19} className="hidden lg:block" />
          <X size={21} className="lg:hidden" />
        </button>
      </div>
      <div className="dossier-tabs" role="tablist" aria-label="参考资料类型">
        {tabs.map((tab) => (
          <button
            key={tab.id}
            type="button"
            role="tab"
            aria-selected={activeTab === tab.id}
            onClick={() => onTabChange(tab.id)}
          >
            {tab.label}
            {!!tab.badge && <span>{tab.badge}</span>}
          </button>
        ))}
      </div>
      <div key={activeTab + activeCaseId} className="dossier-content" role="tabpanel">
        {/* TAB 1: REAL CASE READER */}
        {activeTab === "reader" && (
          <div className="animate-fade-in">
            {!activeCaseId ? (
              <div className="py-4 space-y-4">
                <p>{citations.length ? "选择一篇案例查看原文。" : "本次回答没有引用案例。"}</p>
                {citations.length > 0 && (
                  <div className="space-y-2 pt-3" style={{ borderTop: "1px solid var(--line)" }}>
                    <div className="text-[11.5px] font-semibold" style={{ color: "var(--ink-3)" }}>
                      引用案例
                    </div>
                    <div className="space-y-1.5">
                      {citations.map((c) => (
                        <button
                          key={c.caseId}
                          type="button"
                          onClick={() => onSelectCaseId(c.caseId)}
                          className="pressable w-full text-left px-3 py-2.5 rounded-[4px] flex items-center justify-between gap-2"
                          style={{
                            background: "var(--bg)",
                            border: "1px solid var(--line)",
                          }}
                        >
                          <div className="min-w-0">
                            <span
                              className="font-mono text-[12.5px] font-semibold"
                              style={{ color: "var(--accent)" }}
                            >
                              {c.caseId}
                            </span>
                            {c.leader && (
                              <span className="text-[12.5px] ml-2" style={{ color: "var(--ink)" }}>
                                {c.leader}
                              </span>
                            )}
                          </div>
                          <ChevronRight size={14} style={{ color: "var(--ink-3)" }} />
                        </button>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            ) : caseLoading ? (
              <div className="space-y-4 py-4">
                <div className="font-mono text-[12px]" style={{ color: "var(--accent)" }}>
                  正在调阅 {activeCaseId} 原档...
                </div>
                <div
                  className="h-1.5 w-full rounded-[2px] rail-progress"
                  style={{ background: "var(--hover)" }}
                />
                <div className="space-y-2 pt-2">
                  <div className="h-4 w-3/4 rounded-[2px]" style={{ background: "var(--bg-band)" }} />
                  <div className="h-3 w-1/2 rounded-[2px]" style={{ background: "var(--bg-band)" }} />
                  <div className="h-24 w-full rounded-[4px] mt-4" style={{ background: "var(--bg-band)" }} />
                </div>
              </div>
            ) : caseError ? (
              <div
                className="rounded-[4px] p-4 text-[13px]"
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
                <div className="space-y-2 pb-4" style={{ borderBottom: "1px solid var(--line)" }}>
                  <div className="flex items-center justify-between gap-2 flex-wrap">
                    <span
                      className="font-mono text-[12px] font-bold tracking-wide px-2 py-0.5 rounded-[3px]"
                      style={{
                        background: "var(--accent-soft)",
                        color: "var(--accent)",
                        border: "1px solid var(--accent-line)",
                      }}
                    >
                      {caseDetail.id}
                    </span>
                    <span
                      className="font-mono text-[11px] px-2 py-0.5 rounded-[3px]"
                      style={{
                        background: caseDetail.has_full_text ? "var(--ok-soft)" : "var(--brass-soft)",
                        color: caseDetail.has_full_text ? "var(--ok)" : "var(--brass)",
                      }}
                    >
                      {caseDetail.has_full_text ? "完整正文档案" : "仅简介档案"}
                    </span>
                  </div>

                  <h4
                    className="font-serif-display text-[17px] font-bold leading-snug"
                    style={{ color: "var(--ink)" }}
                  >
                    {caseDetail.title || "未命名案例"}
                  </h4>

                  {sourceQuotes(brief, activeCaseId).map((q, i) => (
                    <div key={i} className="reader-quote">
                      <strong>本次引用 · {q.field === "content" ? "正文" : "简介"}</strong>
                      <p>{q.evidence_quote}</p>
                    </div>
                  ))}

                  {/* Metadata Ledger */}
                  <div className="grid grid-cols-2 gap-2 pt-2 text-[12px]" style={{ color: "var(--ink-2)" }}>
                    <div className="flex items-center gap-1.5">
                      <User size={12.5} style={{ color: "var(--ink-3)" }} />
                      <span>{caseDetail.leader || "未标注领导人"}</span>
                    </div>
                    <div className="flex items-center gap-1.5">
                      <MapPin size={12.5} style={{ color: "var(--ink-3)" }} />
                      <span>
                        {caseDetail.city || "未标注城市"}
                        {caseDetail.city_tier ? ` · ${caseDetail.city_tier}` : ""}
                      </span>
                    </div>
                    <div className="flex items-center gap-1.5">
                      <Award size={12.5} style={{ color: "var(--ink-3)" }} />
                      <span>{caseDetail.rank_current || "未标注职级"}</span>
                    </div>
                    <div className="flex items-center gap-1.5">
                      <FileText size={12.5} style={{ color: "var(--ink-3)" }} />
                      <span>{DOC_TYPE_LABELS[caseDetail.doc_type] || caseDetail.doc_type}</span>
                    </div>
                  </div>
                </div>

                {/* Extracted Structured Experiences */}
                {caseDetail.experiences?.length > 0 && (
                  <div className="space-y-2.5">
                    <div className="flex items-center justify-between">
                      <span
                        className="font-mono text-[11px] font-semibold uppercase tracking-wider"
                        style={{ color: "var(--ink-3)" }}
                      >
                        归纳经验与原文摘录 ({caseDetail.experiences.length})
                      </span>
                    </div>
                    <div className="space-y-2.5">
                      {caseDetail.experiences.map((exp) => (
                        <div
                          key={exp.id}
                          className="rounded-[4px] p-3.5 space-y-1.5 text-[13px]"
                          style={{
                            background: "var(--bg)",
                            border: "1px solid var(--line)",
                          }}
                        >
                          <div className="flex items-center justify-between gap-2">
                            <span className="font-semibold text-[12.5px]" style={{ color: "var(--ink)" }}>
                              {exp.problem}
                            </span>
                            <span
                              className="font-mono text-[10.5px] px-1.5 py-0.5 rounded-[2px] shrink-0"
                              style={{
                                background:
                                  exp.perspective === "AM" ? "var(--accent-soft)" : "var(--cobalt-soft)",
                                color: exp.perspective === "AM" ? "var(--accent)" : "var(--cobalt)",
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
                              className="text-[12px] px-2.5 py-1.5 rounded-[3px]"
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

                {/* Linked Materials */}
                {caseDetail.materials?.length > 0 && (
                  <div className="space-y-2">
                    <div
                      className="font-mono text-[11px] font-semibold uppercase tracking-wider"
                      style={{ color: "var(--ink-3)" }}
                    >
                      关联 CMS 物料 ({caseDetail.materials.length})
                    </div>
                    {caseDetail.materials.map((m) => (
                      <div
                        key={m.id}
                        className="rounded-[4px] p-3 text-[12.5px] space-y-1.5"
                        style={{
                          background: "var(--brass-soft)",
                          border: "1px solid var(--brass-line)",
                        }}
                      >
                        <div className="font-semibold" style={{ color: "var(--ink)" }}>
                          {m.material_title}
                        </div>
                        <div
                          className="flex items-center gap-2 text-[11.5px] font-mono"
                          style={{ color: "var(--brass)" }}
                        >
                          <Paperclip size={11.5} />
                          <span>{m.attachment_count} 个附件</span>
                          {m.attachment_types?.length > 0 && (
                            <span>· {m.attachment_types.join(" / ").toUpperCase()}</span>
                          )}
                        </div>
                      </div>
                    ))}
                  </div>
                )}

                {/* Original Text Preview / Full Toggle */}
                <div className="space-y-2">
                  <div className="flex items-center justify-between">
                    <span
                      className="font-mono text-[11px] font-semibold uppercase tracking-wider"
                      style={{ color: "var(--ink-3)" }}
                    >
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
                    className="rounded-[4px] p-3.5"
                    style={{
                      background: "var(--bg)",
                      border: "1px solid var(--line)",
                    }}
                  >
                    {caseDetail.intro && caseDetail.content && (
                      <details className="mb-3 text-xs">
                        <summary className="cursor-pointer">查看案例简介</summary>
                        <CaseTextView content={caseDetail.intro} />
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
              <section className="case-sources">
                {citations.map((item, index) => {
                  const meta = caseMeta.find((m) => m.case_id === item.caseId);
                  const quotes = sourceQuotes(brief, item.caseId);
                  return (
                    <div className="source-item" key={item.caseId}>
                      <button className="source-name" onClick={() => onSelectCaseId(item.caseId)}>
                        <FileText size={30} strokeWidth={1.45} />
                        <strong>{item.leader || meta?.leader || item.caseId}</strong>
                        <span>[{index + 1}]</span>
                      </button>
                      <div className="source-meta">
                        {[meta?.city, meta?.rank_current, meta && !meta.has_full_text && "仅简介"]
                          .filter(Boolean)
                          .join(" · ")}
                      </div>
                      {meta?.title && <h4>{meta.title}</h4>}
                      {quotes.map((q, i) => (
                        <details key={i}>
                          <summary>
                            {q.field === "intro" ? "简介" : "正文"}摘录
                            {quotes.length > 1 ? " " + (i + 1) : ""}
                            <ChevronDown size={18} />
                          </summary>
                          <p>{q.evidence_quote}</p>
                        </details>
                      ))}
                      <div className="source-foot">
                        <span>{item.caseId}</span>
                        <button onClick={() => onSelectCaseId(item.caseId)}>查看原文</button>
                      </div>
                    </div>
                  );
                })}
              </section>
            )}
            {!citations.length && !materials.length && (
              <div className="no-source">
                <BookOpen size={25} />
                {brief.streaming ? "正在整理相关资料…" : "本次回答没有引用资料"}
                {!brief.streaming && <button onClick={() => onTabChange("trace")}>查看检索过程</button>}
              </div>
            )}

            {/* Materials */}
            {materials.length > 0 && (
              <div className="space-y-2.5 pt-4" style={{ borderTop: "1px solid var(--line)" }}>
                <div
                  className="font-mono text-[11px] font-semibold uppercase tracking-wider"
                  style={{ color: "var(--ink-3)" }}
                >
                  相关物料 ({materials.length})
                </div>
                <div className="space-y-2">
                  {materials.map((m, idx) => (
                    <div
                      key={m.id || idx}
                      className="rounded-[4px] p-3.5 space-y-1.5"
                      style={{
                        background: "var(--bg)",
                        border: "1px solid var(--line)",
                      }}
                    >
                      <div className="text-[13px] font-semibold leading-snug" style={{ color: "var(--ink)" }}>
                        {m.material_title}
                      </div>
                      {m.snippet && (
                        <p
                          className="text-[12px] leading-relaxed line-clamp-2"
                          style={{ color: "var(--ink-2)" }}
                        >
                          {m.snippet}
                        </p>
                      )}
                      <div
                        className="flex items-center justify-between gap-2 pt-1 text-[11px] font-mono"
                        style={{ color: "var(--brass)" }}
                      >
                        <span className="inline-flex items-center gap-1">
                          <Paperclip size={11} />
                          {m.attachment_count ?? 0} 个附件
                          {m.attachment_types?.length
                            ? ` · ${m.attachment_types.join("/").toUpperCase()}`
                            : ""}
                        </span>
                        {m.case_id && <span>关联 {m.case_id}</span>}
                      </div>
                      {m.attachments?.filter((a) => a.name || a.link).length > 0 && (
                        <div className="pt-1.5 space-y-1">
                          {m.attachments
                            .filter((a) => a.name || a.link)
                            .slice(0, 3)
                            .map((att, idx) => (
                              <AttachmentLink key={idx} file={att} />
                            ))}
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        )}

        {/* TAB 3: TRACE AUDIT LEDGER */}
        {activeTab === "trace" && (
          <div className="space-y-4 animate-fade-in">
            {steps.length === 0 ? (
              <div className="py-12 text-[13px]" style={{ color: "var(--ink-3)" }}>
                发起检索后，此处将记录每一步意图诊断、检索路由、硬过滤降级与生成统计。
              </div>
            ) : (
              <>
                {/* Architectural Ledger Summary */}
                <div
                  className="grid grid-cols-3 divide-x rounded-[4px]"
                  style={{
                    background: "var(--bg)",
                    border: "1px solid var(--line)",
                  }}
                >
                  <div className="p-2.5">
                    <div className="font-mono text-[10.5px] uppercase" style={{ color: "var(--ink-3)" }}>
                      INTENT
                    </div>
                    <div
                      className="text-[13px] font-semibold mt-0.5 truncate"
                      style={{ color: "var(--ink)" }}
                    >
                      {intentInfo?.label || "..."}
                    </div>
                  </div>
                  <div className="p-2.5" style={{ borderColor: "var(--line)" }}>
                    <div className="font-mono text-[10.5px] uppercase" style={{ color: "var(--ink-3)" }}>
                      HITS
                    </div>
                    <div
                      className="font-mono text-[13px] font-semibold mt-0.5"
                      style={{ color: "var(--ink)" }}
                    >
                      {retrieveStep ? `${retrieveStep.detail?.count ?? 0} 条` : "..."}
                    </div>
                  </div>
                  <div className="p-2.5" style={{ borderColor: "var(--line)" }}>
                    <div className="font-mono text-[10.5px] uppercase" style={{ color: "var(--ink-3)" }}>
                      ELAPSED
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
                  className="rounded-[4px] p-3.5 space-y-2.5"
                  style={{ background: "var(--bg)", border: "1px solid var(--line)" }}
                >
                  <div className="flex items-center justify-between">
                    <span className="font-mono text-[11.5px] font-bold" style={{ color: "var(--accent)" }}>
                      01 · 意图诊断与条件解析
                    </span>
                    {diagnoseStep && <Check size={14} style={{ color: "var(--ok)" }} />}
                  </div>

                  {intentInfo && (
                    <p className="text-[12px]" style={{ color: "var(--ink-2)" }}>
                      {intentInfo.desc}
                    </p>
                  )}

                  {diagnosis?.terms?.map(({ term, mode, meaning }) => (
                    <div key={term} className="text-[12px] leading-relaxed">
                      <strong>{term}</strong> · {mode === "expand" ? "同时检索" : "术语说明"}　{meaning}
                    </div>
                  ))}
                  {diagnosis?.fallback && (
                    <p className="text-xs" style={{ color: "var(--brass)" }}>
                      模型暂不可用，已按本地规则识别意图。
                    </p>
                  )}
                  {diagnosis?.core_problems?.length > 0 && (
                    <div className="space-y-1.5 pt-1">
                      <div className="text-[11px] font-semibold" style={{ color: "var(--ink-3)" }}>
                        拆解焦点（点击追问）：
                      </div>
                      <div className="flex flex-wrap gap-1.5">
                        {diagnosis.core_problems.map((p, i) => (
                          <button
                            key={i}
                            type="button"
                            onClick={() => onQuickAsk?.(`请详细展开「${p}」的落地辅导步骤`)}
                            className="pressable text-left text-[12px] px-2 py-1 rounded-[3px]"
                            style={{
                              background: "var(--surface)",
                              border: "1px solid var(--line-strong)",
                              color: "var(--ink)",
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
                          className="flex items-center justify-between text-[12px] px-2.5 py-1 rounded-[3px]"
                          style={{ background: "var(--surface)", border: "1px solid var(--line)" }}
                        >
                          <span style={{ color: "var(--ink-3)" }}>{FILTER_LABELS[k] || k}</span>
                          <span className="font-mono font-medium" style={{ color: "var(--ink)" }}>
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
                    className="rounded-[4px] p-3.5 space-y-2"
                    style={{ background: "var(--bg)", border: "1px solid var(--line)" }}
                  >
                    <div className="flex items-center justify-between">
                      <span className="font-mono text-[11.5px] font-bold" style={{ color: "var(--accent)" }}>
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
                            className="font-mono text-[11.5px]"
                            style={{
                              color:
                                retrieveStep.detail.filter_mode === "strict" ? "var(--ok)" : "var(--brass)",
                            }}
                          >
                            {retrieveStep.detail.filter_mode === "strict" ? "严格命中" : "无严格匹配"}
                          </span>
                        </div>
                      )}
                    </div>

                    {retrieveStep.detail?.calls?.map((call, idx) => (
                      <details key={idx} className="text-[12px] pt-1.5">
                        <summary className="cursor-pointer">
                          {{
                            lookup_leader_cases: "按人物查档",
                            search_cases: "检索案例",
                            get_case_detail: "读取案例详情",
                            web_search: "查找公开行业参考",
                            search_materials: "检索物料",
                            get_material_detail: "读取物料详情",
                          }[call.tool] || call.tool}
                          {call.error ? " · 调用失败" : ` · ${call.result?.length ?? 0} 条`}
                        </summary>
                        <pre className="text-[11px] whitespace-pre-wrap break-all pt-2">
                          {JSON.stringify(call, null, 2)}
                        </pre>
                      </details>
                    ))}
                    {retrieveStep.detail?.stop && (
                      <p className="text-xs pt-1" style={{ color: "var(--ink-2)" }}>
                        停止原因　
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
                        className="text-[11.5px] px-2.5 py-1.5 rounded-[3px] flex items-center gap-1.5"
                        style={{
                          background: "var(--brass-soft)",
                          color: "var(--brass)",
                        }}
                      >
                        <AlertTriangle size={12.5} />
                        <span>向量服务不可用，已按原文关键词与主题检索</span>
                      </div>
                    )}
                  </div>
                )}

                {/* Step 03 */}
                {generateStep && (
                  <div
                    className="rounded-[4px] p-3.5 flex items-center justify-between"
                    style={{ background: "var(--bg)", border: "1px solid var(--line)" }}
                  >
                    <div>
                      <div className="font-mono text-[11.5px] font-bold" style={{ color: "var(--accent)" }}>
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
                  className="rounded-[4px] overflow-hidden"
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
