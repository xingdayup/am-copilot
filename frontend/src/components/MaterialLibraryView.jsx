import { useEffect, useState } from "react";
import {
  ArrowUpRight,
  BookOpen,
  Check,
  Copy,
  Download,
  FileText,
  Image as ImageIcon,
  Search,
  Upload,
  X,
} from "lucide-react";
import {
  fetchMaterialAssetsSummary,
  fetchMaterialDocDetail,
  fetchMaterialDocs,
  fetchMaterialPosters,
  searchPostersByImage,
} from "../api";

const TABS = [
  { id: "docs", label: "官方文件", icon: FileText },
  { id: "posters", label: "海报长图", icon: ImageIcon },
];

const DOC_EXT_OPTIONS = [
  { id: "", label: "全部格式" },
  { id: "pdf", label: "PDF 指南" },
  { id: "docx", label: "Word 文案" },
  { id: "xlsx", label: "Excel 话术" },
];

function renderInlineBold(text) {
  const parts = String(text || "").split(/(\*\*[^*]+\*\*)/g);
  return parts.map((seg, i) =>
    seg.startsWith("**") && seg.endsWith("**") ? (
      <strong key={i} style={{ color: "var(--ink)", fontWeight: 600 }}>
        {seg.slice(2, -2)}
      </strong>
    ) : (
      <span key={i}>{seg}</span>
    )
  );
}

function SimpleMarkdownDoc({ content }) {
  const lines = String(content || "").split(/\r?\n/);
  const blocks = [];
  let idx = 0;

  while (idx < lines.length) {
    const raw = lines[idx];
    const line = raw.trim();
    if (!line) {
      idx += 1;
      continue;
    }

    // Markdown table
    if (line.startsWith("|") && idx + 1 < lines.length && /^\|[\s:-]+\|/.test(lines[idx + 1].trim())) {
      const header = line
        .slice(1, -1)
        .split("|")
        .map((c) => c.trim());
      idx += 2;
      const rows = [];
      while (idx < lines.length && lines[idx].trim().startsWith("|")) {
        rows.push(
          lines[idx]
            .trim()
            .slice(1, -1)
            .split("|")
            .map((c) => c.trim())
        );
        idx += 1;
      }
      blocks.push(
        <div
          key={`tbl-${idx}`}
          className="overflow-x-auto my-3 rounded-xl"
          style={{ border: "1px solid var(--line)" }}
        >
          <table className="w-full text-[13px] border-collapse">
            <thead>
              <tr style={{ background: "var(--bg-band)" }}>
                {header.map((h, ci) => (
                  <th
                    key={ci}
                    className="text-left px-3 py-2 font-semibold"
                    style={{ color: "var(--ink)", borderBottom: "1px solid var(--line)" }}
                  >
                    {h}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((r, ri) => (
                <tr key={ri} style={{ borderBottom: "1px solid var(--line)" }}>
                  {r.map((cell, ci) => (
                    <td key={ci} className="px-3 py-2 align-top" style={{ color: "var(--ink-2)" }}>
                      {cell}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      );
      continue;
    }

    // Headings
    const hm = line.match(/^(#{1,4})\s+(.+)$/);
    if (hm) {
      const level = hm[1].length;
      const text = hm[2].trim();
      if (level === 1) {
        blocks.push(
          <h2 key={`h-${idx}`} className="text-[18px] font-bold mt-2 mb-3" style={{ color: "var(--ink)" }}>
            {text}
          </h2>
        );
      } else if (level === 2) {
        blocks.push(
          <h3
            key={`h-${idx}`}
            className="text-[15.5px] font-bold mt-5 mb-2 pb-1.5"
            style={{ color: "var(--accent)", borderBottom: "1px solid var(--line)" }}
          >
            {text}
          </h3>
        );
      } else {
        blocks.push(
          <div key={`h-${idx}`} className="mt-4 mb-1.5 flex items-center gap-2">
            <span
              className="text-[12px] font-semibold px-2.5 py-0.5 rounded-full"
              style={{ background: "var(--accent-soft)", color: "var(--accent-hover)" }}
            >
              {text}
            </span>
          </div>
        );
      }
      idx += 1;
      continue;
    }

    // Unordered list items (including XLSX rows)
    if (line.startsWith("- ")) {
      const items = [];
      while (idx < lines.length && lines[idx].trim().startsWith("- ")) {
        items.push(lines[idx].trim().slice(2));
        idx += 1;
      }
      blocks.push(
        <ul key={`ul-${idx}`} className="space-y-2 my-2">
          {items.map((it, li) => (
            <li
              key={li}
              className="text-[13.5px] leading-relaxed rounded-lg px-3 py-2"
              style={{ background: "var(--bg)", border: "1px solid var(--line)", color: "var(--ink-2)" }}
            >
              {renderInlineBold(it)}
            </li>
          ))}
        </ul>
      );
      continue;
    }

    // Normal paragraph
    const pLines = [line];
    idx += 1;
    while (
      idx < lines.length &&
      lines[idx].trim() &&
      !lines[idx].trim().startsWith("#") &&
      !lines[idx].trim().startsWith("- ") &&
      !lines[idx].trim().startsWith("|")
    ) {
      pLines.push(lines[idx].trim());
      idx += 1;
    }
    blocks.push(
      <p
        key={`p-${idx}`}
        className="text-[14px] leading-7 my-2 whitespace-pre-line"
        style={{ color: "var(--ink-2)" }}
      >
        {renderInlineBold(pLines.join("\n"))}
      </p>
    );
  }

  return <div>{blocks}</div>;
}

export default function MaterialLibraryView({ onAskAboutMaterial }) {
  const [tab, setTab] = useState("docs"); // docs | posters
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(0);
  const [docExt, setDocExt] = useState("");
  const [longOnly, setLongOnly] = useState(false);

  const [summary, setSummary] = useState({ doc_chunks: 0, doc_files: 0, posters: 0 });
  const [items, setItems] = useState([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);

  // Image-to-poster multimodal search state
  const [imageSearchBusy, setImageSearchBusy] = useState(false);
  const [imageSearchInfo, setImageSearchInfo] = useState(null); // { filename, previewUrl, vlmUsed, vlmDesc }
  const [imageSearchError, setImageSearchError] = useState("");
  const [zoomPoster, setZoomPoster] = useState(null);

  // Full document reader modal state
  const [openDoc, setOpenDoc] = useState(null); // { loading, error, data }
  const [docCopied, setDocCopied] = useState(false);

  async function handleOpenDoc(docItem) {
    setDocCopied(false);
    setOpenDoc({ loading: true, error: "", data: docItem });
    try {
      const detail = await fetchMaterialDocDetail(docItem.filename);
      setOpenDoc({ loading: false, error: "", data: detail });
    } catch (e) {
      setOpenDoc({ loading: false, error: e?.message || "读取官方文档全文失败", data: docItem });
    }
  }

  function handleCopyFullDoc(markdown) {
    if (!markdown || !navigator.clipboard) return;
    navigator.clipboard.writeText(markdown).then(() => {
      setDocCopied(true);
      setTimeout(() => setDocCopied(false), 1800);
    });
  }

  useEffect(() => {
    fetchMaterialAssetsSummary()
      .then((res) => setSummary(res || { doc_chunks: 0, doc_files: 0, posters: 0 }))
      .catch(() => {});
  }, []);

  useEffect(() => {
    if (tab === "posters" && imageSearchInfo) return; // keep image-search results active until cleared
    let cancelled = false;
    const timer = setTimeout(() => {
      setLoading(true);
      const req =
        tab === "posters"
          ? fetchMaterialPosters({ q: query.trim() || undefined, long_only: longOnly, limit: 36, offset: page * 36 })
          : fetchMaterialDocs({ q: query.trim() || undefined, ext: docExt || undefined, limit: 30, offset: page * 30 });

      req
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
  }, [tab, query, page, docExt, longOnly, imageSearchInfo]);

  async function handleImageSearch(file) {
    if (!file) return;
    setImageSearchError("");
    setImageSearchBusy(true);
    setTab("posters");
    setPage(0);
    const previewUrl = URL.createObjectURL(file);
    try {
      const res = await searchPostersByImage(file, query.trim());
      setItems(res.items || []);
      setTotal(res.total || 0);
      setImageSearchInfo({
        filename: file.name,
        previewUrl,
        vlmUsed: Boolean(res.vlm_used),
        vlmDesc: res.vlm_description || "",
      });
    } catch (e) {
      URL.revokeObjectURL(previewUrl);
      setImageSearchError(e?.message || "以图搜海报失败");
    } finally {
      setImageSearchBusy(false);
    }
  }

  function clearImageSearch() {
    if (imageSearchInfo?.previewUrl) URL.revokeObjectURL(imageSearchInfo.previewUrl);
    setImageSearchInfo(null);
    setImageSearchError("");
    setPage(0);
  }

  const pageSize = tab === "docs" ? 30 : 36;

  return (
    <div className="h-full flex flex-col min-h-0" style={{ background: "var(--bg)" }}>
      {/* Header + Mode Tabs + Search */}
      <div className="px-5 sm:px-8 pt-6 pb-4 shrink-0" style={{ background: "var(--bg)" }}>
        <div className="max-w-[1120px] mx-auto space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-baseline gap-3">
              <h1
                className="font-serif-display text-[24px] font-bold tracking-tight"
                style={{ color: "var(--ink)" }}
              >
                物料库
              </h1>
              <span className="am-page-tag">
                {tab === "posters"
                  ? `共 ${total.toLocaleString()} 张海报`
                  : `共 ${total.toLocaleString()} 份文件`}
              </span>
            </div>

            <div className="flex items-center gap-2 flex-wrap">
              {TABS.map((t) => {
                const Icon = t.icon;
                const active = tab === t.id;
                const badge =
                  t.id === "posters" && summary.posters > 0
                    ? summary.posters
                    : t.id === "docs" && summary.doc_files > 0
                      ? summary.doc_files
                      : null;
                return (
                  <button
                    key={t.id}
                    type="button"
                    onClick={() => {
                      setTab(t.id);
                      setPage(0);
                      if (t.id !== "posters") clearImageSearch();
                    }}
                    className={`am-filter-chip inline-flex items-center gap-1.5${active ? " active" : ""}`}
                  >
                    <Icon size={13.5} />
                    <span>{t.label}</span>
                    {badge !== null && <span className="text-[11px] opacity-80">({badge})</span>}
                  </button>
                );
              })}
            </div>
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
                  if (imageSearchInfo) clearImageSearch();
                }}
                placeholder={
                  tab === "posters"
                    ? "以文搜海报（如：营养早餐 召集令、读书会、体测、长图）…"
                    : "搜完整官方 PDF 指南、Word 分享语、Excel 话术表（支持穿透正文查整份文件）…"
                }
                className="flex-1 bg-transparent border-0 outline-none text-[14px]"
                style={{ color: "var(--ink)" }}
              />
            </div>

            {tab === "posters" && (
              <>
                <button
                  type="button"
                  onClick={() => {
                    clearImageSearch();
                    setLongOnly((v) => !v);
                    setPage(0);
                  }}
                  className={`am-filter-chip${longOnly ? " active" : ""}`}
                >
                  仅看竖版长图
                </button>
                <label
                  className="am-btn-primary cursor-pointer shrink-0 inline-flex items-center gap-1.5"
                  style={{ height: "42px" }}
                  title="上传任意海报或截图，按视觉配色与语义匹配相似物料海报"
                >
                  <input
                    type="file"
                    accept=".png,.jpg,.jpeg,.webp,image/png,image/jpeg,image/webp"
                    className="hidden"
                    disabled={imageSearchBusy}
                    onChange={(e) => {
                      handleImageSearch(e.target.files?.[0]);
                      e.target.value = "";
                    }}
                  />
                  <Upload size={14.5} />
                  <span>{imageSearchBusy ? "识图检索中…" : "以图搜海报"}</span>
                </label>
              </>
            )}

            {tab === "docs" && (
              <div className="flex items-center gap-1.5">
                {DOC_EXT_OPTIONS.map((opt) => (
                  <button
                    key={opt.id}
                    type="button"
                    onClick={() => {
                      setDocExt(opt.id);
                      setPage(0);
                    }}
                    className={`am-filter-chip${docExt === opt.id ? " active" : ""}`}
                  >
                    {opt.label}
                  </button>
                ))}
              </div>
            )}
          </div>

          {imageSearchInfo && tab === "posters" && (
            <div
              className="rounded-xl px-4 py-3 flex items-center justify-between gap-3 text-[13px]"
              style={{ background: "var(--accent-soft)", border: "1px solid var(--accent-line)" }}
            >
              <div className="flex items-center gap-3 min-w-0">
                <img
                  src={imageSearchInfo.previewUrl}
                  alt={imageSearchInfo.filename}
                  className="w-11 h-11 rounded-lg object-cover shrink-0"
                  style={{ border: "1px solid var(--line-strong)" }}
                />
                <div className="min-w-0">
                  <div className="font-semibold truncate" style={{ color: "var(--accent-hover)" }}>
                    以图搜海报：{imageSearchInfo.filename}
                  </div>
                  <div className="text-[12px] truncate" style={{ color: "var(--ink-2)" }}>
                    {imageSearchInfo.vlmUsed
                      ? `视觉语义 + 构图配色联合匹配：${imageSearchInfo.vlmDesc}`
                      : "已按海报构图宽高比、主色分布与关键词匹配最相似素材"}
                  </div>
                </div>
              </div>
              <button
                type="button"
                onClick={clearImageSearch}
                className="am-filter-chip shrink-0 inline-flex items-center gap-1"
              >
                <X size={13} />
                <span>清除识图</span>
              </button>
            </div>
          )}

          {imageSearchError && (
            <div
              className="rounded-xl px-4 py-2.5 text-[13px]"
              style={{ background: "var(--danger-soft)", border: "1px solid var(--danger)", color: "var(--danger)" }}
            >
              {imageSearchError}
            </div>
          )}
        </div>
      </div>

      {/* Results Area */}
      <div className="flex-1 min-h-0 overflow-y-auto px-5 sm:px-8 py-5">
        <div className="max-w-[1120px] mx-auto">
          {loading || imageSearchBusy ? (
            <div className="flex items-center gap-2.5 py-8 text-[13.5px]" style={{ color: "var(--ink-3)" }}>
              <span className="am-spinner" aria-hidden="true">
                <i />
                <i />
                <i />
              </span>
              <span>
                {imageSearchBusy
                  ? "正在提取视觉特征并检索相似海报…"
                  : tab === "posters"
                    ? "正在加载海报长图索引…"
                    : "正在检索官方 PDF / Word / Excel 正文…"}
              </span>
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
              {tab === "posters" && summary.posters === 0
                ? "当前环境尚未建立本地海报索引（请运行 index_material_assets.py）。"
                : tab === "docs" && summary.doc_files === 0
                  ? "当前环境尚未建立本地物料文档正文索引（请运行 index_material_assets.py）。"
                  : "未检索到匹配物料，请更换关键词。"}
            </div>
          ) : tab === "posters" ? (
            /* TAB 2: Poster & Long Infographic Visual Gallery */
            <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 lg:grid-cols-4 gap-4">
              {items.map((p) => (
                <article
                  key={p.id}
                  className="swiss-card overflow-hidden flex flex-col justify-between"
                  style={{ background: "var(--surface)", border: "1px solid var(--line)" }}
                >
                  <div>
                    <button
                      type="button"
                      onClick={() => setZoomPoster(p)}
                      className="relative w-full block overflow-hidden group"
                      style={{ aspectRatio: "4 / 5", background: "var(--bg-band)" }}
                      title="点击查看完整高清原图"
                    >
                      <img
                        src={p.thumb_url}
                        alt={p.asset_name}
                        loading="lazy"
                        className="w-full h-full object-cover object-top group-hover:scale-[1.03] transition-transform duration-200"
                      />
                      <span
                        className="absolute top-2 left-2 text-[10.5px] font-semibold px-2 py-0.5 rounded-full"
                        style={{ background: "rgba(21, 34, 52, 0.75)", color: "#ffffff" }}
                      >
                        {p.is_long_image ? "竖版长图" : "海报素材"}
                      </span>
                      {p.visual_similarity !== undefined && (
                        <span
                          className="absolute top-2 right-2 text-[10.5px] font-mono font-semibold px-2 py-0.5 rounded-full"
                          style={{ background: "var(--accent)", color: "#ffffff" }}
                        >
                          {Math.round(p.visual_similarity * 100)}%
                        </span>
                      )}
                    </button>

                    <div className="p-3.5 space-y-1.5">
                      <h3
                        className="text-[14px] font-bold leading-snug line-clamp-2"
                        style={{ color: "var(--ink)" }}
                        title={p.asset_name}
                      >
                        {p.asset_name}
                      </h3>
                      <p className="text-[12px] line-clamp-2" style={{ color: "var(--ink-3)" }}>
                        所属物料：{p.article_title}
                      </p>
                    </div>
                  </div>

                  <div
                    className="px-3.5 py-2.5 flex items-center justify-between text-[12px]"
                    style={{ borderTop: "1px solid var(--line)" }}
                  >
                    <span className="font-mono text-[11px]" style={{ color: "var(--ink-3)" }}>
                      {p.width}×{p.height}
                    </span>
                    <button
                      type="button"
                      onClick={() =>
                        onAskAboutMaterial(
                          `请结合内部物料《${p.article_title}》及海报「${p.asset_name}」，梳理 AM 推广和落地使用建议`
                        )
                      }
                      className="pressable font-semibold inline-flex items-center gap-0.5"
                      style={{ color: "var(--accent)" }}
                    >
                      <span>提炼要点</span>
                      <ArrowUpRight size={13} />
                    </button>
                  </div>
                </article>
              ))}
            </div>
          ) : (
            /* TAB 1: Whole Official Documents (1 card = 1 complete file, click to read full Markdown / download) */
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              {items.map((d) => {
                const hitSummary =
                  d.hit_count > 0
                    ? `命中 ${d.hit_count} 处 · ${(d.matched_locators || [d.locator]).slice(0, 3).join(" / ")}`
                    : `完整文档 · ${d.total_chunks || 1} 节`;
                return (
                  <article
                    key={d.filename}
                    className="swiss-card p-5 flex flex-col justify-between gap-3.5"
                    style={{ background: "var(--surface)", border: "1px solid var(--line)" }}
                  >
                    <div className="space-y-2.5">
                      <div className="flex items-center justify-between gap-2 text-[11.5px]">
                        <span className="am-page-tag uppercase font-mono" style={{ fontSize: "10.5px" }}>
                          {d.ext}
                        </span>
                        <span
                          className="text-[11.5px] font-medium truncate"
                          style={{ color: d.hit_count > 0 ? "var(--accent-hover)" : "var(--ink-3)" }}
                          title={hitSummary}
                        >
                          {hitSummary}
                        </span>
                      </div>

                      <button
                        type="button"
                        onClick={() => handleOpenDoc(d)}
                        className="text-left w-full group"
                      >
                        <h3
                          className="text-[15.5px] font-bold leading-snug group-hover:underline"
                          style={{ color: "var(--accent)" }}
                        >
                          {d.asset_name}
                        </h3>
                      </button>

                      <p
                        className="text-[13px] leading-relaxed whitespace-pre-line line-clamp-3"
                        style={{ color: "var(--ink-2)" }}
                      >
                        {d.snippet}
                      </p>
                    </div>

                    <div
                      className="pt-3 flex items-center justify-between gap-2 text-[12px]"
                      style={{ borderTop: "1px solid var(--line)" }}
                    >
                      <span className="truncate min-w-0" style={{ color: "var(--ink-3)" }} title={d.article_title}>
                        所属：{d.article_title}
                      </span>
                      <div className="flex items-center gap-3 shrink-0">
                        <button
                          type="button"
                          onClick={() => handleOpenDoc(d)}
                          className="pressable font-semibold inline-flex items-center gap-1"
                          style={{ color: "var(--ink)" }}
                        >
                          <BookOpen size={13} />
                          <span>查看全文</span>
                        </button>
                        {d.download_url && (
                          <a
                            href={d.download_url}
                            download
                            className="pressable font-medium inline-flex items-center gap-1"
                            style={{ color: "var(--ink-2)" }}
                            title="下载原始文件"
                          >
                            <Download size={13} />
                            <span>原件</span>
                          </a>
                        )}
                        <button
                          type="button"
                          onClick={() =>
                            onAskAboutMaterial(
                              `请结合官方物料《${d.article_title}》的完整文档《${d.asset_name}》，帮我提炼 AM 辅导与落地要点`
                            )
                          }
                          className="pressable font-semibold inline-flex items-center gap-0.5"
                          style={{ color: "var(--accent)" }}
                        >
                          <span>提炼要点</span>
                          <ArrowUpRight size={13.5} />
                        </button>
                      </div>
                    </div>
                  </article>
                );
              })}
            </div>
          )}

          {!imageSearchInfo && (page > 0 || items.length >= pageSize) && (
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
                disabled={items.length < pageSize || (page + 1) * pageSize >= total}
                onClick={() => setPage(page + 1)}
              >
                下一页
              </button>
            </div>
          )}
        </div>
      </div>

      {/* Full Official Document Reader Modal */}
      {openDoc && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="官方文档全文阅读"
          onClick={() => setOpenDoc(null)}
          className="fixed inset-0 z-50 flex items-center justify-center p-4 sm:p-6 animate-fade-in"
          style={{ background: "rgba(15, 23, 38, 0.72)", backdropFilter: "blur(3px)" }}
        >
          <div
            onClick={(e) => e.stopPropagation()}
            className="max-w-4xl w-full max-h-[86vh] flex flex-col rounded-2xl overflow-hidden shadow-2xl"
            style={{ background: "var(--surface)", border: "1px solid var(--line-strong)" }}
          >
            <div
              className="px-5 py-4 flex flex-wrap items-center justify-between gap-3 shrink-0"
              style={{ borderBottom: "1px solid var(--line)", background: "var(--bg)" }}
            >
              <div className="min-w-0 flex-1">
                <div className="flex items-center gap-2">
                  <span className="am-page-tag uppercase font-mono" style={{ fontSize: "10.5px" }}>
                    {openDoc.data?.ext || "DOC"}
                  </span>
                  <h2 className="text-[16px] font-bold truncate" style={{ color: "var(--ink)" }}>
                    {openDoc.data?.asset_name || "官方文件"}
                  </h2>
                </div>
                <div className="text-[12px] truncate mt-1" style={{ color: "var(--ink-3)" }}>
                  所属物料：{openDoc.data?.article_title || "官方物料"}
                  {openDoc.data?.chunk_count ? ` · 共 ${openDoc.data.chunk_count} 节` : ""}
                </div>
              </div>

              <div className="flex items-center gap-2 shrink-0">
                {openDoc.data?.markdown && (
                  <button
                    type="button"
                    onClick={() => handleCopyFullDoc(openDoc.data.markdown)}
                    className="am-filter-chip inline-flex items-center gap-1"
                  >
                    {docCopied ? <Check size={13} /> : <Copy size={13} />}
                    <span>{docCopied ? "已复制" : "复制全文"}</span>
                  </button>
                )}
                {openDoc.data?.download_url && (
                  <a
                    href={openDoc.data.download_url}
                    download
                    className="am-filter-chip inline-flex items-center gap-1"
                  >
                    <Download size={13} />
                    <span>下载原件</span>
                  </a>
                )}
                <button
                  type="button"
                  onClick={() => {
                    const d = openDoc.data;
                    setOpenDoc(null);
                    onAskAboutMaterial(
                      `请结合官方物料《${d?.article_title || ""}》的完整文档《${d?.asset_name || ""}》，帮我提炼 AM 辅导与落地要点`
                    );
                  }}
                  className="am-btn-primary inline-flex items-center gap-1 text-[12.5px]"
                  style={{ height: "34px", padding: "0 12px" }}
                >
                  <span>提炼要点</span>
                  <ArrowUpRight size={13} />
                </button>
                <button
                  type="button"
                  onClick={() => setOpenDoc(null)}
                  aria-label="关闭全文阅读"
                  className="w-8 h-8 rounded-full grid place-items-center"
                  style={{ background: "var(--bg-band)", color: "var(--ink-2)" }}
                >
                  <X size={16} />
                </button>
              </div>
            </div>

            <div className="flex-1 min-h-0 overflow-y-auto px-6 py-5">
              {openDoc.loading ? (
                <div className="flex items-center gap-2.5 py-10 text-[13.5px]" style={{ color: "var(--ink-3)" }}>
                  <span className="am-spinner" aria-hidden="true">
                    <i />
                    <i />
                    <i />
                  </span>
                  <span>正在加载完整文档…</span>
                </div>
              ) : openDoc.error ? (
                <div className="py-8 text-[13.5px]" style={{ color: "var(--danger)" }}>
                  {openDoc.error}
                </div>
              ) : (
                <SimpleMarkdownDoc content={openDoc.data?.markdown || ""} />
              )}
            </div>
          </div>
        </div>
      )}

      {/* Full-Resolution Poster Lightbox */}
      {zoomPoster && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="海报大图预览"
          onClick={() => setZoomPoster(null)}
          className="fixed inset-0 z-50 flex items-center justify-center p-5 animate-fade-in"
          style={{ background: "rgba(15, 23, 38, 0.8)", backdropFilter: "blur(3px)" }}
        >
          <div
            onClick={(e) => e.stopPropagation()}
            className="max-w-4xl w-full rounded-2xl overflow-hidden shadow-2xl"
            style={{ background: "var(--surface)", border: "1px solid var(--line-strong)" }}
          >
            <div
              className="px-4 py-3 flex items-center justify-between gap-3"
              style={{ borderBottom: "1px solid var(--line)" }}
            >
              <div className="min-w-0">
                <div className="text-[14px] font-bold truncate" style={{ color: "var(--ink)" }}>
                  {zoomPoster.asset_name}
                </div>
                <div className="text-[12px] truncate" style={{ color: "var(--ink-3)" }}>
                  所属物料：{zoomPoster.article_title} · {zoomPoster.width}×{zoomPoster.height}
                </div>
              </div>
              <button
                type="button"
                onClick={() => setZoomPoster(null)}
                aria-label="关闭大图预览"
                className="w-8 h-8 rounded-full grid place-items-center shrink-0"
                style={{ background: "var(--bg-band)", color: "var(--ink-2)" }}
              >
                <X size={16} />
              </button>
            </div>
            <div
              className="p-4 flex items-start justify-center max-h-[75vh] overflow-auto"
              style={{ background: "var(--bg)" }}
            >
              <img
                src={zoomPoster.full_url}
                alt={zoomPoster.asset_name}
                className="max-w-full rounded-lg"
                style={{ maxHeight: zoomPoster.is_long_image ? "none" : "68vh", objectFit: "contain" }}
              />
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
