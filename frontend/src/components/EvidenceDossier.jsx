import AttachmentLink from "./AttachmentLink";
import { useEffect, useMemo, useRef, useState } from "react";
import {
  AlertTriangle,
  BookOpen,
  Check,
  ChevronDown,
  ChevronRight,
  Code2,
  Paperclip,
  X,
} from "lucide-react";
import { INTENT_META, STRATEGY_LABELS } from "../data/presets";
import { extractCitations, sourceQuotes } from "../utils/parseAnswer";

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
  const [showRawJson, setShowRawJson] = useState(false);
  const quotesRef = useRef(null);

  const trace = brief?.trace || null;
  const steps = trace?.steps || [];
  const diagnoseStep = steps.find((s) => s.step === "diagnose");
  const retrieveStep = steps.find((s) => s.step === "retrieve");
  const generateStep = steps.find((s) => s.step === "generate");

  const citations = useMemo(() => extractCitations(brief?.text || ""), [brief?.text]);
  const materials = brief?.materials || [];
  const caseMeta = brief?.caseMeta || [];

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
    },
    { id: "trace", label: "检索轨迹" },
  ];

  useEffect(() => {
    if (!activeCaseId || activeTab !== "sources") return;
    quotesRef.current?.scrollIntoView({ block: "nearest", behavior: "smooth" });
  }, [activeCaseId, activeTab]);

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
                      ref={activeCaseId === item.caseId ? quotesRef : null}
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
                        <details
                          key={i}
                          className="source-quote-details"
                          open={activeCaseId === item.caseId}
                        >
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
                  相关物料 ({materials.length})
                </div>
                <div className="space-y-2.5">
                  {materials.map((m, idx) => (
                    <div
                      key={m.id || idx}
                      className="rounded-xl p-3.5 space-y-1.5"
                      style={{
                        background: "var(--bg)",
                        border: "1px solid var(--line)",
                      }}
                    >
                      <div className="text-[13.5px] font-semibold leading-snug" style={{ color: "var(--accent)" }}>
                        {m.material_title}
                      </div>
                      {m.snippet && (
                        <p
                          className="text-[12.5px] leading-relaxed line-clamp-2"
                          style={{ color: "var(--ink-2)" }}
                        >
                          {m.snippet}
                        </p>
                      )}
                      <div
                        className="flex items-center justify-between gap-2 pt-1 text-[11.5px] font-mono"
                        style={{ color: "var(--ink-3)" }}
                      >
                        <span className="inline-flex items-center gap-1">
                          <Paperclip size={11.5} />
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
                            .map((att, aIdx) => (
                              <AttachmentLink key={aIdx} file={att} />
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
                                  : "var(--ink-3)",
                            }}
                          >
                            {retrieveStep.detail.filter_mode === "strict" ? "严格命中" : "无严格匹配"}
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
                            search_materials: "检索物料",
                            get_material_detail: "读取物料详情",
                          }[call.tool] || call.tool}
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
