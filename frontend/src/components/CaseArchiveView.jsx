import { useEffect, useState } from "react";
import {
  Award,
  BookOpen,
  FileText,
  MapPin,
  Paperclip,
  Search,
  User,
  ArrowUpRight,
} from "lucide-react";
import { fetchCaseDetail, fetchCases, fetchTopics } from "../api";
import { DOC_TYPE_LABELS } from "../data/presets";
import CaseTextView from "./CaseTextView";

const DOC_FILTERS = [
  { id: "", label: "全部类型" },
  { id: "am_report", label: "AM 赋能报告" },
  { id: "abo_report", label: "ABO 实践报告" },
  { id: "video_qa", label: "视频问答" },
  { id: "intro_only", label: "仅简介档案" },
  { id: "ppt", label: "PPT 转写" },
  { id: "other", label: "合集" },
  { id: "catalog", label: "目录" },
];

export default function CaseArchiveView({ onAskAboutCase }) {
  const [reading, setReading] = useState(false);
  const [page, setPage] = useState(0);
  const [topics, setTopics] = useState([]);
  const [topic, setTopic] = useState("");
  useEffect(() => { fetchTopics().then(setTopics).catch(() => setTopics([])); }, []);
  const [query, setQuery] = useState("");
  const [docType, setDocType] = useState("");
  const [onlyWithExp, setOnlyWithExp] = useState(false);
  const [items, setItems] = useState([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [selectedId, setSelectedId] = useState(null);
  const [detail, setDetail] = useState(null);
  const [detailLoading, setDetailLoading] = useState(false);

  useEffect(() => {
    let cancelled = false;
    const timer = setTimeout(() => {
      setLoading(true);
      fetchCases({
        q: query.trim() || undefined,
        doc_type: docType || undefined,
        only_with_experiences: onlyWithExp ? "true" : undefined,
        limit: 40, offset: page * 40, topic,
      })
        .then((res) => {
          if (cancelled) return;
          setItems(res.items || []);
          setTotal(res.total || 0);
          setSelectedId(res.items?.[0]?.id || null);
        })
        .catch(() => {
          if (!cancelled) setItems([]);
        })
        .finally(() => {
          if (!cancelled) setLoading(false);
        });
    }, 180);

    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [query, docType, onlyWithExp, page, topic]);

  useEffect(() => {
    if (!selectedId) {
      setDetail(null);
      return;
    }
    let cancelled = false;
    setDetailLoading(true);
    fetchCaseDetail(selectedId)
      .then((res) => {
        if (!cancelled) setDetail(res);
      })
      .catch(() => {
        if (!cancelled) setDetail(null);
      })
      .finally(() => {
        if (!cancelled) setDetailLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [selectedId]);

  return (
    <div className="h-full flex min-h-0 mx-auto w-full max-w-[1280px]" style={{ background: "var(--bg)" }}>
      {/* Left: Searchable Swiss Case Directory */}
      <div className="flex-1 min-w-0 flex flex-col h-full">
        {/* Filter Bar */}
        <div
          className="px-4 sm:px-6 py-3.5 space-y-2.5 shrink-0"
          style={{
            background: "var(--surface)",
            borderBottom: "1px solid var(--line)",
          }}
        >
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <span className="font-mono text-[11px] font-bold tracking-[0.12em] uppercase mr-2.5" style={{ color: "var(--accent)" }}>
                案例库
              </span>
              <span className="font-serif-display text-[16px] font-bold" style={{ color: "var(--ink)" }}>
                一线案例
              </span>
            </div>
            <span className="font-mono text-[12px]" style={{ color: "var(--ink-3)" }}>
              共检索到 {total} 篇案例
            </span>
          </div>

          <div className="flex flex-wrap items-center gap-2.5">
            <div
              className="flex-1 min-w-[220px] h-9 px-3 rounded-[4px] flex items-center gap-2"
              style={{
                background: "var(--bg)",
                border: "1px solid var(--line-strong)",
              }}
            >
              <Search size={14} style={{ color: "var(--ink-3)" }} />
              <input
                type="text"
                value={query}
                onChange={(e) => { setQuery(e.target.value); setPage(0); }}
                placeholder="按案例编号、标题、领导人姓名或城市检索..."
                className="flex-1 bg-transparent border-0 outline-none text-[13px]"
                style={{ color: "var(--ink)" }}
              />
            </div>

            <select aria-label="按经验主题筛选" value={topic}
              onChange={(e) => { setTopic(e.target.value); setPage(0); }}
              className="h-9 px-2 text-xs rounded border" style={{ background: "var(--bg)", borderColor: "var(--line)" }}>
              <option value="">全部经验主题</option>
              {topics.map((t) => <option key={t.topic} value={t.topic}>{t.topic} · {t.count} 篇</option>)}
            </select>
            <div className="flex items-center gap-1.5 flex-wrap">
              {DOC_FILTERS.map((f) => {
                const active = docType === f.id;
                return (
                  <button
                    key={f.id || "all"}
                    type="button"
                    onClick={() => { setDocType(f.id); setPage(0); }}
                    className="pressable h-8 px-2.5 rounded-[4px] text-[12px] font-medium"
                    style={{
                      background: active ? "var(--ink)" : "var(--bg)",
                      color: active ? "var(--surface)" : "var(--ink-2)",
                      border: `1px solid ${active ? "var(--ink)" : "var(--line)"}`,
                    }}
                  >
                    {f.label}
                  </button>
                );
              })}

              <button
                type="button"
                onClick={() => { setOnlyWithExp((v) => !v); setPage(0); }}
                className="pressable h-8 px-2.5 rounded-[4px] text-[12px] font-medium"
                style={{
                  background: onlyWithExp ? "var(--accent-soft)" : "var(--bg)",
                  color: onlyWithExp ? "var(--accent)" : "var(--ink-2)",
                  border: `1px solid ${onlyWithExp ? "var(--accent-line)" : "var(--line)"}`,
                }}
              >
                仅看有摘录或经验
              </button>
            </div>
          </div>
        </div>

        {/* Tabular Directory */}
        <div className="flex-1 min-h-0 overflow-y-auto">
          {loading ? (
            <div className="p-8 font-mono text-[12.5px]" style={{ color: "var(--ink-3)" }}>
              正在读取案例档案目录...
            </div>
          ) : items.length === 0 ? (
            <div className="p-12 text-center text-[13.5px]" style={{ color: "var(--ink-3)" }}>
              没有找到匹配的案例记录，请尝试调整关键词或筛选条件。
            </div>
          ) : (
            <div className="divide-y" style={{ borderColor: "var(--line)" }}>
              {items.map((item) => {
                const active = item.id === selectedId;
                return (
                  <button
                    key={item.id}
                    type="button"
                    onClick={() => {setSelectedId(item.id);setReading(true)}}
                    className="w-full text-left px-4 sm:px-6 py-3 flex items-start justify-between gap-4 transition-colors duration-150"
                    style={{
                      background: active ? "var(--accent-soft)" : "transparent",
                      borderColor: "var(--line)",
                    }}
                    onMouseEnter={(e) => {
                      if (!active) e.currentTarget.style.background = "var(--surface)";
                    }}
                    onMouseLeave={(e) => {
                      if (!active) e.currentTarget.style.background = "transparent";
                    }}
                  >
                    <div className="min-w-0 flex-1 space-y-1">
                      <div className="flex items-center gap-2.5 flex-wrap">
                        <span
                          className="font-mono text-[12px] font-bold"
                          style={{ color: "var(--accent)" }}
                        >
                          {item.id}
                        </span>
                        <span className="text-[14px] font-semibold truncate" style={{ color: "var(--ink)" }}>
                          {item.title || "未命名案例"}
                        </span>
                      </div>

                      <div className="flex items-center gap-3 flex-wrap text-[12px]" style={{ color: "var(--ink-2)" }}>
                        <span>{item.leader || "未标注领导人"}</span>
                        {item.city && <span>· {item.city}{item.city_tier ? ` (${item.city_tier})` : ""}</span>}
                        {item.rank_current && <span>· {item.rank_current}</span>}
                        <span style={{ color: "var(--ink-3)" }}>
                          · {DOC_TYPE_LABELS[item.doc_type] || item.doc_type}
                        </span>
                      </div>
                    </div>

                    <div className="flex items-center gap-2 shrink-0 pt-0.5 font-mono text-[11px]">
                      {item.exp_count > 0 && (
                        <span
                          className="px-2 py-0.5 rounded-[3px]"
                          style={{
                            background: "var(--surface)",
                            border: "1px solid var(--line)",
                            color: "var(--ink)",
                          }}
                        >
                          {item.exp_count} 条
                        </span>
                      )}
                      {item.material_count > 0 && (
                        <span
                          className="px-2 py-0.5 rounded-[3px]"
                          style={{
                            background: "var(--brass-soft)",
                            color: "var(--brass)",
                          }}
                        >
                          {item.material_count} 物料
                        </span>
                      )}
                    </div>
                  </button>
                );
              })}
            </div>
          )}
        </div>
        {total > 40 && <div className="flex gap-4 items-center justify-center py-3 text-xs border-t" style={{ borderColor: "var(--line)" }}>
          <button className="disabled:opacity-40" disabled={page === 0} onClick={() => setPage(page-1)}>上一页</button>
          {page+1} / {Math.ceil(total/40)}
          <button className="disabled:opacity-40" disabled={(page+1)*40 >= total} onClick={() => setPage(page+1)}>下一页</button>
        </div>}
      </div>

      {/* Right: Persistent Case Dossier Reader */}
      <aside
        className={`${reading ? "fixed inset-0 z-40 flex w-full" : "hidden"} lg:static lg:flex lg:w-[380px] shrink-0 flex-col h-full`}
        style={{
          background: "var(--surface)",
          borderLeft: "1px solid var(--line)",
        }}
      >
        <button className="lg:hidden p-3 border-b text-left" onClick={()=>setReading(false)}>← 返回案例库</button>
        {detailLoading ? (
          <div className="p-6 font-mono text-[12.5px]" style={{ color: "var(--ink-3)" }}>
            正在载入案例详情...
          </div>
        ) : !detail ? (
          <div className="p-8 text-[13px]" style={{ color: "var(--ink-3)" }}>
            从左侧选择任意一篇案例，即可查阅结构化经验与完整正文。
          </div>
        ) : (
          <div className="flex-1 min-h-0 overflow-y-auto p-5 space-y-4 animate-fade-in">
            <div className="space-y-2.5 pb-4" style={{ borderBottom: "1px solid var(--line)" }}>
              <div className="flex items-center justify-between gap-2">
                <span className="font-mono text-[12px] font-bold" style={{ color: "var(--accent)" }}>
                  {detail.id}
                </span>
                <button
                  type="button"
                  onClick={() =>
                    onAskAboutCase(
                      detail.leader
                        ? `请梳理${detail.leader}（${detail.id}）的核心做法与 AM 赋能启发`
                        : `请梳理案例 ${detail.id}（${detail.title}）的核心可借鉴经验`
                    )
                  }
                  className="pressable h-7 px-2.5 rounded-[4px] text-[12px] font-semibold inline-flex items-center gap-1"
                  style={{
                    background: "var(--accent)",
                    color: "var(--surface)",
                  }}
                >
                  <span>提炼案例做法</span>
                  <ArrowUpRight size={13} />
                </button>
              </div>

              <h3 className="font-serif-display text-[18px] font-bold leading-snug" style={{ color: "var(--ink)" }}>
                {detail.title}
              </h3>

              <div className="grid grid-cols-2 gap-2 text-[12px] pt-1" style={{ color: "var(--ink-2)" }}>
                <div className="flex items-center gap-1.5">
                  <User size={12.5} style={{ color: "var(--ink-3)" }} />
                  <span>{detail.leaders?.join("、") || detail.leader || "未标注"}</span>
                </div>
                <div className="flex items-center gap-1.5">
                  <MapPin size={12.5} style={{ color: "var(--ink-3)" }} />
                  <span>{detail.city || "未标注"}{detail.city_tier ? ` · ${detail.city_tier}` : ""}</span>
                </div>
                <div className="flex items-center gap-1.5">
                  <Award size={12.5} style={{ color: "var(--ink-3)" }} />
                  <span>{detail.rank_current || "未标注"}</span>
                </div>
                <div className="flex items-center gap-1.5">
                  <FileText size={12.5} style={{ color: "var(--ink-3)" }} />
                  <span>{detail.has_full_text ? "完整正文" : "仅简介"}</span>
                </div>
              </div>
            </div>

            {detail.intro && detail.content && (
              <details className="text-[13px]">
                <summary className="cursor-pointer">案例简介</summary>
                <CaseTextView content={detail.intro} />
              </details>
            )}
            {detail.experiences?.length > 0 && (
              <div className="space-y-2.5">
                <div className="font-mono text-[11px] font-bold uppercase tracking-wider" style={{ color: "var(--ink-3)" }}>
                  归纳经验与原文摘录 ({detail.experiences.length})
                </div>
                {detail.experiences.map((exp) => (
                  <div
                    key={exp.id}
                    className="rounded-[4px] p-3.5 space-y-1.5 text-[13px]"
                    style={{ background: "var(--bg)", border: "1px solid var(--line)" }}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-semibold" style={{ color: "var(--ink)" }}>{exp.problem}</span>
                      <span className="font-mono text-[10.5px]" style={{ color: "var(--accent)" }}>
                        {exp.perspective}
                      </span>
                    </div>
                    <p style={{ color: "var(--ink-2)" }}>{exp.insight}</p>
                  </div>
                ))}
              </div>
            )}

            {detail.materials?.length > 0 && (
              <div className="space-y-2">
                <div className="font-mono text-[11px] font-bold uppercase tracking-wider" style={{ color: "var(--ink-3)" }}>
                  关联物料 ({detail.materials.length})
                </div>
                {detail.materials.map((m) => (
                  <div
                    key={m.id}
                    className="rounded-[4px] p-3 text-[12.5px] flex items-center justify-between gap-2"
                    style={{ background: "var(--brass-soft)", border: "1px solid var(--brass-line)" }}
                  >
                    <span className="font-medium truncate" style={{ color: "var(--ink)" }}>{m.material_title}</span>
                    <span className="font-mono text-[11px] shrink-0" style={{ color: "var(--brass)" }}>
                      <Paperclip size={11} className="inline mr-1" />
                      {m.attachment_count}
                    </span>
                  </div>
                ))}
              </div>
            )}

            <div className="space-y-2">
              <div className="font-mono text-[11px] font-bold uppercase tracking-wider" style={{ color: "var(--ink-3)" }}>
                档案原文
              </div>
              <div
                className="rounded-[4px] p-4"
                style={{ background: "var(--bg)", border: "1px solid var(--line)" }}
              >
                <CaseTextView content={detail.content || detail.intro || ""} />
              </div>
            </div>
          </div>
        )}
      </aside>
    </div>
  );
}
