import { useEffect, useState } from "react";
import {
  ArrowUpRight,
  Award,
  FileText,
  MapPin,
  Paperclip,
  Plus,
  Search,
  User,
} from "lucide-react";
import { fetchCaseDetail, fetchCases, fetchTopics } from "../api";
import { DOC_TYPE_LABELS } from "../data/presets";
import CaseTextView from "./CaseTextView";
import TopicSelect from "./TopicSelect";

export default function CaseArchiveView({ onAskAboutCase, onOpenAddCase }) {
  const [reading, setReading] = useState(false);
  const [page, setPage] = useState(0);
  const [topics, setTopics] = useState([]);
  const [topic, setTopic] = useState("");
  useEffect(() => {
    fetchTopics().then(setTopics).catch(() => setTopics([]));
  }, []);
  const [query, setQuery] = useState("");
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
        limit: 40,
        offset: page * 40,
        topic,
      })
        .then((res) => {
          if (cancelled) return;
          setItems(res.items || []);
          setTotal(res.total || 0);
          setSelectedId(null);
          setReading(false);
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
  }, [query, page, topic]);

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
    <div className="h-full flex min-h-0 w-full" style={{ background: "var(--bg)" }}>
      {/* Left: Card-based Case Directory */}
      <div className={`${reading ? "hidden" : "flex"} flex-1 min-w-0 flex-col h-full`}>
        <div className="px-5 sm:px-8 pt-6 pb-4 shrink-0" style={{ background: "var(--bg)" }}>
          <div className="max-w-[1120px] mx-auto space-y-4">
          <div className="flex items-baseline gap-3">
            <h1
              className="font-serif-display text-[24px] font-bold tracking-tight"
              style={{ color: "var(--ink)" }}
            >
              案例库
            </h1>
            <span className="am-page-tag">共 {total.toLocaleString()} 篇</span>
          </div>

          <div className="flex items-center justify-between gap-8">
            <div className="flex items-center gap-3 flex-1 min-w-0">
              <div className="am-search-pill flex-1 min-w-0">
                <Search size={15} style={{ color: "var(--ink-3)" }} />
                <input
                  type="text"
                  value={query}
                  onChange={(e) => {
                    setQuery(e.target.value);
                    setPage(0);
                  }}
                  placeholder="搜索案例编号、标题、领导人姓名或城市…"
                  className="flex-1 min-w-0 bg-transparent border-0 outline-none text-[14px]"
                  style={{ color: "var(--ink)" }}
                />
              </div>

              <TopicSelect
                ariaLabel="按经验主题筛选"
                value={topic}
                onChange={(v) => {
                  setTopic(v);
                  setPage(0);
                }}
                options={[
                  { value: "", label: "全部主题" },
                  ...topics.map((t) => ({ value: t.topic, label: `${t.topic} · ${t.count} 篇` })),
                ]}
              />
            </div>

            {onOpenAddCase && (
              <button
                type="button"
                className="am-btn-primary shrink-0"
                style={{ height: "42px" }}
                onClick={onOpenAddCase}
              >
                <Plus size={15} />
                <span>新增案例</span>
              </button>
            )}
          </div>

          </div>
        </div>

        {/* Cards List */}
        <div className="flex-1 min-h-0 overflow-y-auto px-5 sm:px-8 py-6">
          <div className="max-w-[1120px] mx-auto">
          {loading ? (
            <div className="flex items-center gap-2.5 py-8 text-[13.5px]" style={{ color: "var(--ink-3)" }}>
              <span className="am-spinner" aria-hidden="true">
                <i />
                <i />
                <i />
              </span>
              <span>正在读取案例档案目录…</span>
            </div>
          ) : items.length === 0 ? (
            <div
              className="py-12 px-6 text-center text-[14px] rounded-2xl"
              style={{
                background: "var(--surface)",
                border: "1px solid var(--line)",
                color: "var(--ink-3)",
              }}
            >
              没有找到匹配的案例记录，请尝试调整关键词或筛选条件。
            </div>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              {items.map((item) => {
                const active = item.id === selectedId;
                const tags = [
                  item.leader,
                  item.city ? `${item.city}${item.city_tier ? ` · ${item.city_tier}` : ""}` : item.city_tier,
                  item.rank_current,
                  DOC_TYPE_LABELS[item.doc_type] || item.doc_type,
                ].filter(Boolean);
                return (
                  <button
                    key={item.id}
                    type="button"
                    onClick={() => {
                      setSelectedId(item.id);
                      setReading(true);
                    }}
                    className="swiss-card w-full text-left p-5 flex flex-col justify-between gap-3.5"
                    style={{
                      background: "var(--surface)",
                      border: `1px solid ${active ? "var(--accent)" : "var(--line)"}`,
                      boxShadow: active ? "0 0 0 2px rgba(44, 84, 156, 0.14), var(--shadow-sm)" : "var(--shadow-sm)",
                    }}
                  >
                    <div className="space-y-2.5">
                      <div className="flex items-start justify-between gap-2.5">
                        <strong
                          className="text-[16px] font-bold leading-snug line-clamp-2"
                          style={{ color: "var(--accent)" }}
                        >
                          {item.title || "未命名案例"}
                        </strong>
                        <span
                          className="font-mono text-[11.5px] shrink-0 pt-0.5"
                          style={{ color: "var(--ink-3)" }}
                        >
                          {item.id}
                        </span>
                      </div>

                      <div className="flex flex-wrap gap-1.5">
                        {tags.map((tag, i) => (
                          <span key={i} className="am-page-tag">
                            {tag}
                          </span>
                        ))}
                      </div>
                    </div>

                    {(item.exp_count > 0 || item.material_count > 0) && (
                      <div
                        className="flex items-center justify-end gap-2 pt-2.5 text-[12px]"
                        style={{ borderTop: "1px solid var(--line)", color: "var(--ink-3)" }}
                      >
                        <div className="flex items-center gap-2 font-mono text-[11.5px]">
                          {item.exp_count > 0 && (
                            <span style={{ color: "var(--accent-hover)" }}>{item.exp_count} 条经验</span>
                          )}
                          {item.material_count > 0 && (
                            <span>{item.material_count} 物料</span>
                          )}
                        </div>
                      </div>
                    )}
                  </button>
                );
              })}
            </div>
          )}
          </div>
        </div>

        {total > 40 && (
          <div
            className="flex gap-4 items-center justify-center py-3 text-[13px] shrink-0"
            style={{ borderTop: "1px solid var(--line)", background: "var(--surface)", color: "var(--ink-2)" }}
          >
            <button
              type="button"
              className="am-filter-chip"
              disabled={page === 0}
              onClick={() => setPage(page - 1)}
            >
              上一页
            </button>
            <span className="font-mono text-[12.5px]">
              {page + 1} / {Math.ceil(total / 40)}
            </span>
            <button
              type="button"
              className="am-filter-chip"
              disabled={(page + 1) * 40 >= total}
              onClick={() => setPage(page + 1)}
            >
              下一页
            </button>
          </div>
        )}
      </div>

      {/* Full-page Case Detail Reader (only when a card is clicked) */}
      <aside
        className={`${reading ? "flex flex-1 min-w-0" : "hidden"} flex-col h-full`}
        style={{ background: "var(--bg)" }}
      >
        <div
          className="px-5 sm:px-8 shrink-0"
          style={{ borderBottom: "1px solid var(--line)" }}
        >
          <div className="max-w-[1120px] mx-auto">
            <button
              type="button"
              className="py-3.5 text-left text-[13.5px] font-semibold"
              style={{ color: "var(--accent)" }}
              onClick={() => {
                setReading(false);
                setSelectedId(null);
              }}
            >
              ← 返回案例库
            </button>
          </div>
        </div>

        {detailLoading ? (
          <div className="px-5 sm:px-8 py-6 flex items-center gap-2 text-[13px]" style={{ color: "var(--ink-3)" }}>
            <span className="am-spinner" aria-hidden="true">
              <i />
              <i />
              <i />
            </span>
            <span>正在载入案例详情…</span>
          </div>
        ) : !detail ? (
          <div className="px-5 sm:px-8 py-8 text-[13.5px]" style={{ color: "var(--ink-3)" }}>
            从左侧选择任意一篇案例，即可查阅结构化经验与完整正文。
          </div>
        ) : (
          <div className="flex-1 min-h-0 overflow-y-auto px-5 sm:px-8 py-6">
            <div className="max-w-[1120px] mx-auto space-y-5 animate-fade-in">
            <div className="space-y-3 pb-4" style={{ borderBottom: "1px solid var(--line)" }}>
              <div className="flex items-center justify-between gap-2">
                <span className="font-mono text-[12px]" style={{ color: "var(--ink-3)" }}>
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
                  className="am-btn-primary"
                  style={{ minHeight: "32px", padding: "0 13px", fontSize: "12.5px" }}
                >
                  <span>提炼案例做法</span>
                  <ArrowUpRight size={13.5} />
                </button>
              </div>

              <h3 className="text-[18px] font-bold leading-snug" style={{ color: "var(--ink)" }}>
                {detail.title}
              </h3>

              <div className="grid grid-cols-2 gap-2 text-[12.5px] pt-1" style={{ color: "var(--ink-2)" }}>
                <div className="flex items-center gap-1.5">
                  <User size={13} style={{ color: "var(--accent)" }} />
                  <span>{detail.leaders?.join("、") || detail.leader || "未标注"}</span>
                </div>
                <div className="flex items-center gap-1.5">
                  <MapPin size={13} style={{ color: "var(--accent)" }} />
                  <span>
                    {detail.city || "未标注"}
                    {detail.city_tier ? ` · ${detail.city_tier}` : ""}
                  </span>
                </div>
                <div className="flex items-center gap-1.5">
                  <Award size={13} style={{ color: "var(--accent)" }} />
                  <span>{detail.rank_current || "未标注"}</span>
                </div>
                <div className="flex items-center gap-1.5">
                  <FileText size={13} style={{ color: "var(--accent)" }} />
                  <span>{detail.has_full_text ? "完整正文" : "仅简介"}</span>
                </div>
              </div>
            </div>

            {detail.intro && detail.content && (
              <details className="text-[13px]">
                <summary className="cursor-pointer font-semibold" style={{ color: "var(--accent)" }}>
                  展开案例简介
                </summary>
                <div className="pt-2">
                  <CaseTextView content={detail.intro} />
                </div>
              </details>
            )}

            {detail.experiences?.length > 0 && (
              <div className="space-y-2.5">
                <div className="text-[13px] font-bold" style={{ color: "var(--ink)" }}>
                  归纳经验与原文摘录 ({detail.experiences.length})
                </div>
                {detail.experiences.map((exp) => (
                  <div
                    key={exp.id}
                    className="rounded-xl p-3.5 space-y-1.5 text-[13px]"
                    style={{ background: "var(--bg)", border: "1px solid var(--line)" }}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-semibold" style={{ color: "var(--ink)" }}>
                        {exp.problem}
                      </span>
                      <span className="am-page-tag" style={{ fontSize: "11px" }}>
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
                <div className="text-[13px] font-bold" style={{ color: "var(--ink)" }}>
                  关联物料 ({detail.materials.length})
                </div>
                {detail.materials.map((m) => (
                  <div
                    key={m.id}
                    className="rounded-xl p-3 text-[12.5px] flex items-center justify-between gap-2"
                    style={{ background: "var(--accent-soft)", border: "1px solid var(--accent-line)" }}
                  >
                    <span className="font-medium truncate" style={{ color: "var(--ink)" }}>
                      {m.material_title}
                    </span>
                    <span className="font-mono text-[11.5px] shrink-0" style={{ color: "var(--accent-hover)" }}>
                      <Paperclip size={11} className="inline mr-1" />
                      {m.attachment_count}
                    </span>
                  </div>
                ))}
              </div>
            )}

            <div className="space-y-2">
              <div className="text-[13px] font-bold" style={{ color: "var(--ink)" }}>
                档案原文
              </div>
              <div
                className="rounded-2xl p-4"
                style={{ background: "var(--bg)", border: "1px solid var(--line)" }}
              >
                <CaseTextView content={detail.content || detail.intro || ""} />
              </div>
            </div>
            </div>
          </div>
        )}
      </aside>
    </div>
  );
}
