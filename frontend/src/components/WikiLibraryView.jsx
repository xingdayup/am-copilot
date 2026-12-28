import { useEffect, useMemo, useState } from "react";
import {
  AlertTriangle,
  ArrowUpRight,
  BookMarked,
  BookOpen,
  CheckCircle2,
  ChevronRight,
  FileText,
  History,
  RefreshCw,
  Search,
  ShieldCheck,
  User,
  X,
} from "lucide-react";
import {
  compileWiki,
  fetchCaseDetail,
  fetchWikiPage,
  fetchWikiPages,
  lintWiki,
} from "../api";
import CaseTextView from "./CaseTextView";
import TopicSelect from "./TopicSelect";

const KIND_FILTERS = [
  { id: "", label: "全部百科" },
  { id: "playbook", label: "场景打法" },
  { id: "challenge", label: "卡点攻坚" },
  { id: "leader", label: "标杆人物" },
];

function InlineMarkdown({ text, resolvedLinks, onOpenWiki, onOpenCase }) {
  const tokenRe = /(\[\[[^\[\]\n]{1,60}\]\]|\[CASE[A-Z0-9]{4,}\]|\*\*[^*\n]+\*\*|`[^`\n]+`)/g;
  const parts = String(text || "").split(tokenRe);
  return parts.map((part, idx) => {
    if (!part) return null;
    if (part.startsWith("[[") && part.endsWith("]]")) {
      const target = part.slice(2, -2).trim();
      const linked = resolvedLinks?.[target];
      if (linked) {
        return (
          <button
            key={idx}
            type="button"
            className="wiki-link-pill"
            onClick={() => onOpenWiki(linked.id)}
            title={`跳转至：${linked.title}`}
          >
            <span>{target}</span>
            <ArrowUpRight size={12} />
          </button>
        );
      }
      return (
        <span key={idx} className="wiki-link-dead" title="尚未编译该百科页">
          {target}
        </span>
      );
    }
    if (/^\[CASE[A-Z0-9]{4,}\]$/.test(part)) {
      const cid = part.slice(1, -1);
      return (
        <button
          key={idx}
          type="button"
          className="wiki-case-pill"
          onClick={() => onOpenCase(cid)}
          title={`核对原档 ${cid}`}
        >
          {cid}
        </button>
      );
    }
    if (part.startsWith("**") && part.endsWith("**")) {
      return <strong key={idx}>{part.slice(2, -2)}</strong>;
    }
    if (part.startsWith("`") && part.endsWith("`")) {
      return (
        <code key={idx} className="wiki-inline-code">
          {part.slice(1, -1)}
        </code>
      );
    }
    return <span key={idx}>{part}</span>;
  });
}

function WikiMarkdown({ body, resolvedLinks, onOpenWiki, onOpenCase }) {
  const blocks = useMemo(() => {
    const lines = String(body || "").split(/\r?\n/);
    const out = [];
    let i = 0;
    while (i < lines.length) {
      const line = lines[i].trim();
      if (!line) {
        i += 1;
        continue;
      }
      if (line.startsWith("# ")) {
        i += 1;
        continue; // Rendered in article header
      }
      if (line.startsWith("## ")) {
        out.push({ type: "h2", text: line.slice(3).trim() });
        i += 1;
        continue;
      }
      if (line.startsWith("### ")) {
        out.push({ type: "h3", text: line.slice(4).trim() });
        i += 1;
        continue;
      }
      if (line.startsWith("|")) {
        const tableLines = [];
        while (i < lines.length && lines[i].trim().startsWith("|")) {
          tableLines.push(lines[i].trim());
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
            .filter((r) => !/^\|?[\s:-]+\|/.test(r.replace(/\|/g, " ").trim()) && !/^[:\-\s|]+$/.test(r))
            .map(parseRow);
          out.push({ type: "table", headers, rows });
        }
        continue;
      }
      if (line.startsWith("- ") || line.startsWith("* ")) {
        const items = [];
        while (i < lines.length && (lines[i].trim().startsWith("- ") || lines[i].trim().startsWith("* "))) {
          items.push(lines[i].trim().slice(2).trim());
          i += 1;
        }
        out.push({ type: "ul", items });
        continue;
      }
      out.push({ type: "p", text: line });
      i += 1;
    }
    return out;
  }, [body]);

  return (
    <div className="wiki-prose">
      {blocks.map((block, idx) => {
        if (block.type === "h2") {
          return (
            <h2 key={idx} className="wiki-h2">
              {block.text}
            </h2>
          );
        }
        if (block.type === "h3") {
          return (
            <h3 key={idx} className="wiki-h3">
              {block.text}
            </h3>
          );
        }
        if (block.type === "ul") {
          return (
            <ul key={idx} className="wiki-ul">
              {block.items.map((item, j) => (
                <li key={j}>
                  <InlineMarkdown
                    text={item}
                    resolvedLinks={resolvedLinks}
                    onOpenWiki={onOpenWiki}
                    onOpenCase={onOpenCase}
                  />
                </li>
              ))}
            </ul>
          );
        }
        if (block.type === "table") {
          return (
            <div key={idx} className="wiki-table-wrap">
              <table className="wiki-table">
                <thead>
                  <tr>
                    {block.headers.map((h, j) => (
                      <th key={j}>{h}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {block.rows.map((row, r) => (
                    <tr key={r}>
                      {row.map((cell, c) => (
                        <td key={c}>
                          <InlineMarkdown
                            text={cell}
                            resolvedLinks={resolvedLinks}
                            onOpenWiki={onOpenWiki}
                            onOpenCase={onOpenCase}
                          />
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          );
        }
        return (
          <p key={idx} className="wiki-p">
            <InlineMarkdown
              text={block.text}
              resolvedLinks={resolvedLinks}
              onOpenWiki={onOpenWiki}
              onOpenCase={onOpenCase}
            />
          </p>
        );
      })}
    </div>
  );
}

export default function WikiLibraryView({
  initialPageId = null,
  onClearInitialPage,
  onAskAboutWiki,
  onNotify,
  onStatsChange,
}) {
  const [kind, setKind] = useState("");
  const [query, setQuery] = useState("");
  const [listing, setListing] = useState({
    total: 0,
    all_total: 0,
    verified_count: 0,
    needs_review_count: 0,
    counts: { playbook: 0, challenge: 0, leader: 0 },
    items: [],
    recent_logs: [],
  });
  const [loading, setLoading] = useState(true);
  const [selectedId, setSelectedId] = useState(initialPageId || null);
  const [detail, setDetail] = useState(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [busyAction, setBusyAction] = useState("");
  const [lintReport, setLintReport] = useState(null);
  const [showLogs, setShowLogs] = useState(false);

  // Raw case verification slide-over drawer
  const [inspectCaseId, setInspectCaseId] = useState(null);
  const [inspectCase, setInspectCase] = useState(null);
  const [inspectLoading, setInspectLoading] = useState(false);

  useEffect(() => {
    if (initialPageId) {
      setSelectedId(initialPageId);
      setKind("");
      setQuery("");
      onClearInitialPage?.();
    }
  }, [initialPageId]);

  function loadList(keepSelection = true) {
    setLoading(true);
    return fetchWikiPages({ kind: kind || undefined, q: query.trim() || undefined })
      .then((res) => {
        setListing(res);
        setSelectedId((prev) => {
          if (keepSelection && prev && res.items.some((x) => x.id === prev)) return prev;
          if (initialPageId && res.items.some((x) => x.id === initialPageId)) return initialPageId;
          return null;
        });
      })
      .catch(() => {})
      .finally(() => setLoading(false));
  }

  useEffect(() => {
    const timer = setTimeout(() => {
      loadList(true);
    }, 140);
    return () => clearTimeout(timer);
  }, [kind, query]);

  useEffect(() => {
    if (!selectedId) {
      setDetail(null);
      return;
    }
    let cancelled = false;
    setDetailLoading(true);
    fetchWikiPage(selectedId)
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

  useEffect(() => {
    if (!inspectCaseId) {
      setInspectCase(null);
      return;
    }
    let cancelled = false;
    setInspectLoading(true);
    fetchCaseDetail(inspectCaseId)
      .then((res) => {
        if (!cancelled) setInspectCase(res);
      })
      .catch(() => {
        if (!cancelled) setInspectCase(null);
      })
      .finally(() => {
        if (!cancelled) setInspectLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [inspectCaseId]);

  async function handleRunLint() {
    setBusyAction("lint");
    try {
      const report = await lintWiki();
      setLintReport(report);
      await loadList(true);
      if (selectedId) {
        const refreshed = await fetchWikiPage(selectedId).catch(() => null);
        if (refreshed) setDetail(refreshed);
      }
      onStatsChange?.();
      onNotify?.(
        report.error_count === 0
          ? `体检完成：${report.verified_count}/${report.total_pages} 篇已核验`
          : `体检发现 ${report.error_count} 处错误、${report.warning_count} 处提醒`,
        report.error_count === 0 ? "success" : "info"
      );
    } catch (e) {
      onNotify?.(e?.message || "百科体检失败", "error");
    } finally {
      setBusyAction("");
    }
  }

  async function handleCompile(pageId = null, force = false) {
    setBusyAction(pageId ? "refresh_one" : "compile_all");
    try {
      const res = await compileWiki({ pageId, force, useLlm: true });
      setLintReport(res.lint || null);
      await loadList(true);
      const targetId = pageId || res.compiled?.[0] || selectedId;
      if (targetId) {
        setSelectedId(targetId);
        const refreshed = await fetchWikiPage(targetId).catch(() => null);
        if (refreshed) setDetail(refreshed);
      }
      onStatsChange?.();
      onNotify?.(
        res.compiled?.length
          ? `已编译更新 ${res.compiled.length} 篇百科（核验通过 ${res.lint?.verified_count ?? 0}/${res.lint?.total_pages ?? 0}）`
          : "所有百科页面均已是最新快照，无需重编"
      );
    } catch (e) {
      onNotify?.(e?.message || "百科编译失败", "error");
    } finally {
      setBusyAction("");
    }
  }

  function askPromptForPage(page) {
    if (!page) return "";
    if (page.kind === "leader") {
      return `请结合 ${page.leader} 的一线案例，总结可借鉴的实操做法与 AM 辅导建议`;
    }
    return `请结合「${page.topic || page.title}」的方法论与真实案例，给出一套可落地的 ABO 辅导方案`;
  }

  return (
    <div className={`wiki-layout${selectedId ? "" : " wiki-home"}`}>
      {/* Directory & controls (full page until a card is clicked) */}
      <aside className="wiki-sidebar">
        <div className="wiki-side-head">
          <div className="flex items-baseline gap-3">
            <h1 className="font-serif-display text-[24px] font-bold tracking-tight" style={{ color: "var(--ink)" }}>
              方法论
            </h1>
            <span className="am-page-tag">共 {listing.all_total.toLocaleString()} 篇</span>
          </div>

          <div className="flex items-center justify-between gap-8">
            <div className="flex items-center gap-3 flex-1 min-w-0">
              <div className="am-search-pill flex-1 min-w-0">
                <Search size={15} style={{ color: "var(--ink-3)" }} />
                <input
                  type="text"
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                  placeholder="搜索主题、打法或领导人…"
                  aria-label="搜索方法论"
                  className="flex-1 min-w-0 bg-transparent border-0 outline-none text-[14px]"
                  style={{ color: "var(--ink)" }}
                />
              </div>

              <TopicSelect
                ariaLabel="按主题筛选"
                value={kind}
                onChange={setKind}
                options={[
                  { value: "", label: "全部主题" },
                  ...KIND_FILTERS.filter((f) => f.id).map((f) => ({
                    value: f.id,
                    label: `${f.label} · ${listing.counts?.[f.id] ?? 0} 篇`,
                  })),
                ]}
              />
            </div>

            <div className="flex items-center gap-2 shrink-0">
              <button
                type="button"
                className="wiki-tool-btn"
                style={{ height: "42px", padding: "0 14px", borderRadius: "999px" }}
                disabled={Boolean(busyAction)}
                onClick={handleRunLint}
                title="执行全库引用核验与过期检测"
              >
                <ShieldCheck size={15} />
                <span>{busyAction === "lint" ? "体检中…" : "Lint 体检"}</span>
              </button>
              <button
                type="button"
                className="wiki-tool-btn"
                style={{ height: "42px", padding: "0 14px", borderRadius: "999px" }}
                onClick={() => setShowLogs((v) => !v)}
                title="查看百科更新与体检日志"
              >
                <History size={15} />
                <span>日志</span>
              </button>
              <button
                type="button"
                className="am-btn-primary shrink-0"
                style={{ height: "42px" }}
                disabled={Boolean(busyAction)}
                onClick={() => handleCompile(null, false)}
                title="增量编译新增或过期的方法论页面"
              >
                <RefreshCw size={15} className={busyAction === "compile_all" ? "animate-spin" : ""} />
                <span>{busyAction === "compile_all" ? "编译中…" : "增量更新"}</span>
              </button>
            </div>
          </div>
        </div>

        {lintReport && !selectedId && (
          <div className={`wiki-lint-bar ${lintReport.error_count > 0 ? "has-err" : "ok"}`}>
            <div className="flex items-center gap-2 text-[13px] font-medium">
              {lintReport.error_count > 0 ? <AlertTriangle size={15} /> : <CheckCircle2 size={15} />}
              <span>
                全库 Lint 体检：{lintReport.verified_count}/{lintReport.total_pages} 篇已核验 ·{" "}
                {lintReport.stale_count} 篇待刷新 · {lintReport.error_count} 错误 / {lintReport.warning_count} 提醒
              </span>
            </div>
            <button type="button" onClick={() => setLintReport(null)} aria-label="关闭体检栏">
              <X size={14} />
            </button>
          </div>
        )}

        {showLogs && (
          <div className="wiki-log-box">
            <div className="wiki-log-head">
              <span>近期编译与体检日志（log.md）</span>
              <button type="button" onClick={() => setShowLogs(false)} aria-label="关闭日志">
                <X size={13} />
              </button>
            </div>
            {listing.recent_logs?.length ? (
              <ul>
                {listing.recent_logs.map((line, i) => (
                  <li key={i}>{line.replace(/[`*]/g, "")}</li>
                ))}
              </ul>
            ) : (
              <p className="text-xs opacity-70">暂无变更记录</p>
            )}
          </div>
        )}

        <div className={`wiki-list${!loading && !listing.items.length ? " is-empty" : ""}`}>
          {loading ? (
            <div className="wiki-empty">正在加载方法论目录…</div>
          ) : !listing.items.length ? (
            <div className="wiki-empty">
              <BookMarked size={28} className="mx-auto mb-2 opacity-40" />
              <p>{listing.all_total === 0 ? "当前资料库尚未编译方法论" : "没有匹配该筛选条件的百科页"}</p>
            </div>
          ) : (
            listing.items.map((item) => {
              const active = item.id === selectedId;
              return (
                <button
                  key={item.id}
                  type="button"
                  className={`wiki-card${active ? " active" : ""}`}
                  onClick={() => setSelectedId(item.id)}
                >
                  <div className="wiki-card-top">
                    <span className={`wiki-kind-badge kind-${item.kind}`}>{item.kind_label}</span>
                    <span className={`wiki-status-dot ${item.status === "verified" ? "ok" : "warn"}`}>
                      {item.status === "verified" ? "已核验" : "待核实"}
                    </span>
                  </div>
                  <div className="wiki-card-title">{item.title}</div>
                  <p className="wiki-card-summary">{item.summary}</p>
                  <div className="wiki-card-foot">
                    <span>覆盖 {item.source_count} 份含正文原档</span>
                    <ChevronRight size={14} className="opacity-50" />
                  </div>
                </button>
              );
            })
          )}
        </div>
      </aside>

      {/* Article reader (full page after clicking a card) */}
      <section className="wiki-reader">
        {selectedId && (
          <div className="wiki-back-bar">
            <div className="wiki-back-inner">
              <button
                type="button"
                className="py-3.5 text-left text-[13.5px] font-semibold"
                style={{ color: "var(--accent)" }}
                onClick={() => {
                  setSelectedId(null);
                  setDetail(null);
                }}
              >
                ← 返回方法论
              </button>
            </div>
          </div>
        )}

        {lintReport && (
          <div className={`wiki-lint-bar ${lintReport.error_count > 0 ? "has-err" : "ok"}`}>
            <div className="flex items-center gap-2 text-[13px] font-medium">
              {lintReport.error_count > 0 ? <AlertTriangle size={15} /> : <CheckCircle2 size={15} />}
              <span>
                全库 Lint 体检：{lintReport.verified_count}/{lintReport.total_pages} 篇已核验 ·{" "}
                {lintReport.stale_count} 篇待刷新 · {lintReport.error_count} 错误 / {lintReport.warning_count} 提醒
              </span>
            </div>
            <button type="button" onClick={() => setLintReport(null)} aria-label="关闭体检栏">
              <X size={14} />
            </button>
          </div>
        )}

        {detailLoading ? (
          <div className="wiki-reader-empty">正在读取方法论百科…</div>
        ) : !detail ? (
          <div className="wiki-reader-empty">
            <BookOpen size={30} className="opacity-35 mb-2" />
            <p>请从列表中选择一篇方法论，或点击「增量更新」生成初始页面。</p>
          </div>
        ) : (
          <article className="wiki-article">
            <header className="wiki-article-head">
              <div className="wiki-meta-row">
                <span className={`wiki-kind-badge kind-${detail.kind}`}>{detail.kind_label}</span>
                <span className={`wiki-verify-pill ${detail.status === "verified" ? "ok" : "warn"}`}>
                  {detail.status === "verified" ? <CheckCircle2 size={13} /> : <AlertTriangle size={13} />}
                  <span>{detail.status === "verified" ? "原档引用已核验" : "待人工核实"}</span>
                </span>
                <span className="wiki-meta-chip">
                  {detail.compiler === "llm" ? "大模型编撰" : "规则摘录编译"}
                </span>
                <span className="wiki-meta-chip">覆盖 {detail.source_count} 份原档</span>
                {detail.updated_at && <span className="wiki-meta-time">更新于 {detail.updated_at}</span>}
              </div>

              <div className="wiki-title-bar">
                <h1>{detail.title}</h1>
                <div className="wiki-head-actions">
                  <button
                    type="button"
                    className="wiki-tool-btn"
                    disabled={Boolean(busyAction)}
                    onClick={() => handleCompile(detail.id, true)}
                  >
                    <RefreshCw size={13.5} className={busyAction === "refresh_one" ? "animate-spin" : ""} />
                    <span>刷新此页</span>
                  </button>
                  {onAskAboutWiki && (
                    <button
                      type="button"
                      className="wiki-tool-btn primary"
                      onClick={() => onAskAboutWiki(askPromptForPage(detail))}
                    >
                      <span>以此方法论去备课</span>
                      <ArrowUpRight size={14} />
                    </button>
                  )}
                </div>
              </div>
            </header>

            {detail.lint_issues?.length > 0 && (
              <div className="wiki-issue-box" role="region" aria-label="核验提醒">
                <div className="wiki-issue-title">
                  <AlertTriangle size={14} />
                  <span>当前页面核验提醒（{detail.lint_issues.length} 项）</span>
                </div>
                <ul>
                  {detail.lint_issues.map((iss, i) => (
                    <li key={i}>
                      <strong>[{iss.code}]</strong> {iss.message}
                      {iss.suggestion && <small>建议：{iss.suggestion}</small>}
                    </li>
                  ))}
                </ul>
              </div>
            )}

            <WikiMarkdown
              body={detail.body}
              resolvedLinks={detail.resolved_links}
              onOpenWiki={(id) => setSelectedId(id)}
              onOpenCase={(cid) => setInspectCaseId(cid)}
            />

            {detail.cited_cases?.length > 0 && (
              <section className="wiki-sources-box" aria-label="引用原档核对">
                <div className="wiki-sources-head">
                  <FileText size={15} />
                  <span>本页引用的 SQLite 真实原档（点击即刻核对原文）</span>
                </div>
                <div className="wiki-sources-grid">
                  {detail.cited_cases.map((c) => (
                    <button
                      key={c.case_id}
                      type="button"
                      className="wiki-source-card"
                      onClick={() => setInspectCaseId(c.case_id)}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="wiki-case-pill">{c.case_id}</span>
                        <span className="text-[11.5px]" style={{ color: "var(--ink-3)" }}>
                          {c.has_full_text ? "含正文" : "仅简介"}
                        </span>
                      </div>
                      <strong className="wiki-source-title">{c.title}</strong>
                      <small className="wiki-source-meta">
                        <User size={11.5} className="inline mr-1 opacity-70" />
                        {[c.leader || "未署名", c.city_tier || c.city, c.rank_current].filter(Boolean).join(" · ")}
                      </small>
                    </button>
                  ))}
                </div>
              </section>
            )}
          </article>
        )}
      </section>

      {/* Slide-over raw case verification drawer */}
      {inspectCaseId && (
        <div className="wiki-drawer-scrim" onClick={() => setInspectCaseId(null)}>
          <aside className="wiki-case-drawer" onClick={(e) => e.stopPropagation()} aria-label="原档原文核对">
            <div className="wiki-drawer-head">
              <div>
                <span className="wiki-case-pill">{inspectCaseId}</span>
                <span className="ml-2 text-xs" style={{ color: "var(--ink-3)" }}>
                  SQLite 原档真源核对
                </span>
              </div>
              <button
                type="button"
                className="rail-close"
                onClick={() => setInspectCaseId(null)}
                aria-label="关闭原档抽屉"
              >
                <X size={16} />
              </button>
            </div>
            <div className="wiki-drawer-body">
              {inspectLoading ? (
                <div className="wiki-empty">正在读取案例原档…</div>
              ) : !inspectCase ? (
                <div className="wiki-empty">未找到原档 {inspectCaseId}</div>
              ) : (
                <>
                  <h3 className="text-[17px] font-bold mb-2" style={{ color: "var(--ink)" }}>
                    {inspectCase.title}
                  </h3>
                  <div className="flex flex-wrap gap-2 text-xs mb-4" style={{ color: "var(--ink-3)" }}>
                    {inspectCase.leader && <span>领导人：{inspectCase.leader}</span>}
                    {(inspectCase.city || inspectCase.city_tier) && (
                      <span>属地：{[inspectCase.city, inspectCase.city_tier].filter(Boolean).join(" · ")}</span>
                    )}
                    {inspectCase.rank_current && <span>职级：{inspectCase.rank_current}</span>}
                  </div>
                  {inspectCase.intro && (
                    <div className="mb-4">
                      <div className="text-xs font-semibold mb-1.5" style={{ color: "var(--accent)" }}>
                        案例简介
                      </div>
                      <CaseTextView content={inspectCase.intro} />
                    </div>
                  )}
                  {inspectCase.content && (
                    <div>
                      <div className="text-xs font-semibold mb-1.5" style={{ color: "var(--accent)" }}>
                        原档正文
                      </div>
                      <CaseTextView content={inspectCase.content} />
                    </div>
                  )}
                </>
              )}
            </div>
          </aside>
        </div>
      )}
    </div>
  );
}
