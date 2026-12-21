import AttachmentLink from "./AttachmentLink";
import { useEffect, useState } from "react";
import { ArrowUpRight, Paperclip, Search } from "lucide-react";
import { fetchMaterials } from "../api";

const HOT_TOPICS = ["免疫", "代谢健康", "营养早餐", "长客会", "七夕", "蛋白粉", "PPT", "开场"];

export default function MaterialLibraryView({ onAskAboutMaterial }) {
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(0);
  const [items, setItems] = useState([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let cancelled = false;
    const timer = setTimeout(() => {
      setLoading(true);
      fetchMaterials({ q: query.trim() || undefined, limit: 36, offset: page * 36 })
        .then((res) => {
          if (cancelled) return;
          setItems(res.items || []);
          setTotal(res.total || 0);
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
  }, [query, page]);

  return (
    <div className="h-full flex flex-col min-h-0" style={{ background: "var(--bg)" }}>
      {/* Header + Search */}
      <div
        className="px-5 sm:px-8 pt-6 pb-4 shrink-0"
        style={{
          background: "var(--bg)",
          borderBottom: "1px solid var(--line)",
        }}
      >
        <div className="max-w-[1120px] mx-auto space-y-4">
          <div className="flex flex-wrap items-baseline justify-between gap-2">
            <div className="flex items-baseline gap-3">
              <h1
                className="font-serif-display text-[24px] font-bold tracking-tight"
                style={{ color: "var(--ink)" }}
              >
                物料库
              </h1>
              <span className="am-page-tag">
                {query.trim()
                  ? `当前页 ${items.length} 篇相关物料`
                  : `共收录 ${total.toLocaleString()} 篇内部物料`}
              </span>
            </div>
            <span className="text-[13px]" style={{ color: "var(--ink-3)" }}>
              内部物料与历史活动资料检索
            </span>
          </div>

          <div className="flex flex-wrap items-center gap-3">
            <div className="am-search-pill flex-1 min-w-[260px]">
              <Search size={15} style={{ color: "var(--ink-3)" }} />
              <input
                type="text"
                value={query}
                onChange={(e) => {
                  setQuery(e.target.value);
                  setPage(0);
                }}
                placeholder="检索海报、PPT、课程视频、产品卖点或历史活动方案…"
                className="flex-1 bg-transparent border-0 outline-none text-[14px]"
                style={{ color: "var(--ink)" }}
              />
            </div>

            <div className="flex items-center gap-2 flex-wrap">
              {HOT_TOPICS.map((t) => {
                const active = query.trim() === t;
                return (
                  <button
                    key={t}
                    type="button"
                    onClick={() => {
                      setQuery(active ? "" : t);
                      setPage(0);
                    }}
                    className={`am-filter-chip${active ? " active" : ""}`}
                  >
                    {t}
                  </button>
                );
              })}
            </div>
          </div>
        </div>
      </div>

      {/* Results Grid */}
      <div className="flex-1 min-h-0 overflow-y-auto px-5 sm:px-8 py-6">
        <div className="max-w-[1120px] mx-auto">
          {loading ? (
            <div className="flex items-center gap-2.5 py-8 text-[13.5px]" style={{ color: "var(--ink-3)" }}>
              <span className="am-spinner" aria-hidden="true">
                <i />
                <i />
                <i />
              </span>
              <span>正在检索 CMS 物料索引…</span>
            </div>
          ) : items.length === 0 ? (
            <div
              className="py-12 text-center text-[14px] rounded-2xl"
              style={{
                background: "var(--surface)",
                border: "1px solid var(--line)",
                color: "var(--ink-3)",
              }}
            >
              未检索到匹配物料，请更换关键词。
            </div>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
              {items.map((item) => (
                <article
                  key={item.id}
                  className="swiss-card p-5 flex flex-col justify-between gap-4"
                  style={{
                    background: "var(--surface)",
                    border: "1px solid var(--line)",
                  }}
                >
                  <div className="space-y-3">
                    <div className="flex items-center justify-between gap-2 text-[11.5px]">
                      <span
                        className="inline-flex items-center gap-1 font-medium"
                        style={{ color: "var(--ink-3)" }}
                      >
                        <Paperclip size={12} />
                        {item.attachment_count} 个附件
                      </span>
                      <div className="flex items-center gap-1.5">
                        {(item.attachment_types || []).slice(0, 3).map((tp) => (
                          <span key={tp} className="am-page-tag uppercase" style={{ fontSize: "10.5px" }}>
                            {tp}
                          </span>
                        ))}
                      </div>
                    </div>

                    <h3
                      className="text-[16px] font-bold leading-snug line-clamp-2"
                      style={{ color: "var(--accent)" }}
                    >
                      {item.material_title || "未命名物料"}
                    </h3>

                    <p
                      className="text-[13px] leading-relaxed line-clamp-3"
                      style={{ color: "var(--ink-2)" }}
                    >
                      {item.snippet || "该条目主要包含多媒体或附件资源。"}
                    </p>

                    {item.attachments?.filter((a) => a.name || a.link).length > 0 && (
                      <div className="pt-1 space-y-1">
                        {item.attachments
                          .filter((a) => a.name || a.link)
                          .slice(0, 2)
                          .map((att, idx) => (
                            <AttachmentLink key={idx} file={att} />
                          ))}
                      </div>
                    )}
                  </div>

                  <div
                    className="pt-3 flex items-center justify-between"
                    style={{ borderTop: "1px solid var(--line)" }}
                  >
                    <span className="font-mono text-[11.5px]" style={{ color: "var(--ink-3)" }}>
                      CMS #{item.article_id || item.id}
                    </span>
                    <button
                      type="button"
                      onClick={() =>
                        onAskAboutMaterial(
                          `请结合内部物料《${item.material_title}》，梳理 AM 辅导团队落地的核心要点与关联案例`
                        )
                      }
                      className="pressable text-[12.5px] font-semibold inline-flex items-center gap-1"
                      style={{ color: "var(--accent)" }}
                    >
                      <span>提炼辅导要点</span>
                      <ArrowUpRight size={13.5} />
                    </button>
                  </div>
                </article>
              ))}
            </div>
          )}

          {(page > 0 || items.length === 36) && (
            <div className="flex justify-center items-center gap-4 py-6 text-[13px]" style={{ color: "var(--ink-2)" }}>
              <button
                type="button"
                className="am-filter-chip"
                disabled={page === 0}
                onClick={() => setPage(page - 1)}
              >
                上一页
              </button>
              <span>第 {page + 1} 页</span>
              <button
                type="button"
                className="am-filter-chip"
                disabled={items.length < 36 || (!query && (page + 1) * 36 >= total)}
                onClick={() => setPage(page + 1)}
              >
                下一页
              </button>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
