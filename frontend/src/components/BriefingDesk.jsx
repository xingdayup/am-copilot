import { useEffect, useRef, useState } from "react";
import {
  ArrowRight,
  ArrowUp,
  ArrowUpRight,
  BookMarked,
  BookOpen,
  Check,
  ChevronRight,
  Copy,
  FileText,
  Files,
  Layers,
  MessageSquare,
  Quote,
  RefreshCw,
  Scale,
} from "lucide-react";
import AnswerRenderer from "./AnswerRenderer";
import EvidenceDossier from "./EvidenceDossier";
import { scenarios } from "../data/presets";
import { copyText, extractCitations } from "../utils/parseAnswer";
import "./workspace.css";

const prompts = [
  [MessageSquare, "业务辅导", "如何辅导领导人解决"],
  [FileText, "案例提炼", "请从案例中提炼可借鉴的做法，主题是"],
  [Scale, "对比分析", "对比"],
  [Layers, "找物料", "帮我找内部物料，主题是"],
];

function Composer({ draft, setDraft, send, streaming, home }) {
  const input = useRef(null);
  const [expanded, setExpanded] = useState(false);

  const activeMode = prompts.findIndex(([, , prefix]) => draft.startsWith(prefix));

  useEffect(() => {
    const el = input.current;
    if (!el) return;
    el.style.height = "auto";
    const next = Math.min(el.scrollHeight, home ? 150 : 128);
    el.style.height = Math.max(next, 40) + "px";
    setExpanded(next > 54 || draft.includes("\n"));
  }, [draft, home]);

  function submit(e) {
    e.preventDefault();
    if (streaming) return;
    if (!draft.trim()) return input.current?.focus();
    send(draft.trim());
  }

  return (
    <form className={home ? "composer composer-hero" : "composer composer-follow"} onSubmit={submit}>
      <div className={`input-box${expanded ? " expanded" : ""}`}>
        <textarea
          value={draft}
          ref={input}
          rows={1}
          aria-label="输入业务问题"
          placeholder={
            home
              ? "输入人物、主题或具体的业务问题…"
              : "补充条件或继续追问…"
          }
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) submit(e);
          }}
        />
        {home ? (
          <button type="submit" className="hero-send" disabled={streaming} aria-label="发送问题">
            <span>检索</span>
            <ArrowRight size={15} />
          </button>
        ) : (
          <button
            type="submit"
            className="chat-send"
            disabled={streaming || !draft.trim()}
            aria-label="发送问题"
            title="发送 (Enter)"
          >
            <ArrowUp size={17} />
          </button>
        )}
      </div>

      {home && (
        <div className="mode-pills" role="group" aria-label="提问类型">
          {prompts.map(([Icon, label, prefix], i) => {
            const selected = activeMode === i;
            return (
              <button
                type="button"
                key={label}
                aria-pressed={selected}
                onClick={() => {
                  const current = activeMode >= 0 ? prompts[activeMode][2] : "";
                  const clean = current && draft.startsWith(current) ? draft.slice(current.length) : draft;
                  setDraft(selected ? clean : prefix + clean);
                  input.current?.focus();
                }}
              >
                <Icon size={13.5} />
                <span>{label}</span>
              </button>
            );
          })}
        </div>
      )}
    </form>
  );
}

function Home({ stats, switchView, composer, send }) {
  const [page, setPage] = useState(0);
  const items = scenarios(stats?.exampleNames).slice(page * 6, page * 6 + 6);

  return (
    <div className="welcome">
      <div className="welcome-center animate-fade-up">
        <p className="welcome-eyebrow" lang="en">AM COPILOT</p>
        <h1 className="welcome-slogan" lang="en">
          Ascertain the source
          <br />
          Materialize the insight
          <br />
          Catalyze the impact
        </h1>
        <p className="welcome-sub">
          安利一线案例提炼与业务赋能工作台 · 获取可迁移做法、辅导步骤与沟通话术
        </p>

        <div className="welcome-controls">
          {composer}

          <div className="suggestions" role="group" aria-label="常用备课场景">
            {items.map(([title, question]) => (
              <button
                type="button"
                key={title}
                title={question}
                onClick={() => send(question)}
              >
                <span>{title}</span>
                <ArrowUpRight size={13} />
              </button>
            ))}
            <button
              type="button"
              className="suggestion-refresh"
              onClick={() => setPage(1 - page)}
              title="换一组常用问题"
            >
              <RefreshCw size={12.5} />
              <span>换一组</span>
            </button>
          </div>
        </div>

        {stats && (
          <footer className="knowledge">
            <button type="button" onClick={() => switchView("cases")}>
              {stats.cases.toLocaleString()} 篇案例
            </button>
            <span className="knowledge-dot">·</span>
            <span>{stats.experiences.toLocaleString()} 条经验</span>
            <span className="knowledge-dot">·</span>
            <button type="button" onClick={() => switchView("materials")}>
              {stats.materials.toLocaleString()} 份物料
            </button>
            {stats.wiki_pages > 0 && (
              <>
                <span className="knowledge-dot">·</span>
                <button type="button" onClick={() => switchView("wiki")}>
                  {stats.wiki_pages} 篇方法论百科
                </button>
              </>
            )}
          </footer>
        )}
      </div>
    </div>
  );
}

function Turn({
  question,
  reply,
  selected,
  showSources,
  showTrace,
  read,
  openWiki,
  streaming,
  send,
  notify,
  panelOpen,
}) {
  const [copied, setCopied] = useState("");
  const citations = extractCitations(reply.text);
  const steps = reply.trace?.steps || [];
  const retrieveStep = steps.find((s) => s.step === "retrieve")?.detail;
  const generation = steps.find((s) => s.step === "generate")?.detail;
  const wikiRefs = reply.wikiRefs?.length ? reply.wikiRefs : retrieveStep?.wiki_refs || [];
  const clarifyCard = reply.clarifyCard || generation?.clarify_card || null;
  const local = generation?.mode === "extractive";
  const followUps =
    generation?.coaching && !reply.streaming && !streaming && !/话术|复盘表/.test(question || "");

  const elapsedSec = generation?.elapsed
    ? `${generation.elapsed}s`
    : reply.finishedAt && reply.startedAt
      ? `${((reply.finishedAt - reply.startedAt) / 1000).toFixed(1)}s`
      : null;

  async function copy(full) {
    try {
      await navigator.clipboard.writeText(full ? reply.text : copyText(reply.text));
      setCopied(full ? "all" : "body");
      setTimeout(() => setCopied(""), 1600);
    } catch {
      notify("复制失败，请检查浏览器权限", "error");
    }
  }

  return (
    <section className="chat-turn">
      <div className="turn-row turn-user">
        <div className="bubble-user">
          <p>{question}</p>
        </div>
      </div>

      <div className="turn-row turn-assistant">
        <div className="assistant-block">
          <div className="assistant-head">
            <span className="assistant-name">AM Copilot</span>

            {reply.streaming ? (
              <span className="assistant-status" aria-live="polite">
                <span className="am-spinner" aria-hidden="true">
                  <i />
                  <i />
                  <i />
                </span>
                <span>
                  {reply.text
                    ? "正在回复"
                    : ["正在理解问题", "正在查找相关资料", "正在思考回复"][Math.min(steps.length, 2)]}
                  …
                </span>
              </span>
            ) : (
              <button
                type="button"
                className="assistant-time"
                onClick={showTrace}
                title="查看检索过程"
              >
                <span>
                  {local ? "基于本地资料" : elapsedSec ? `已完成 ${elapsedSec}` : "检索过程"}
                </span>
                <ChevronRight size={13} />
              </button>
            )}

            {(!panelOpen || !selected) && (
              <button
                type="button"
                className="source-toggle"
                onClick={showSources}
                aria-label="查看参考资料"
              >
                <BookOpen size={14} />
                <span>参考资料{citations.length ? ` (${citations.length})` : ""}</span>
              </button>
            )}
          </div>

          {reply.streaming && !reply.text && <div className="rail-progress h-[2px] mb-3" />}

          {reply.error ? (
            <div className="turn-error" role="alert">
              {reply.text}
            </div>
          ) : clarifyCard && !reply.streaming ? (
            <div className="clarify-card" role="region" aria-label={clarifyCard.title || "我先确认一下"}>
              <div className="clarify-head">
                <span className="clarify-kicker">{clarifyCard.title || "我先确认一下"}</span>
                {clarifyCard.preserved?.length > 0 && (
                  <span className="clarify-scope">
                    已保留条件：{clarifyCard.preserved.join(" · ")}
                  </span>
                )}
              </div>
              <p className="clarify-question">{clarifyCard.question}</p>
              <div className="clarify-options">
                {(clarifyCard.options || []).map((opt, idx) => (
                  <button
                    type="button"
                    key={idx}
                    className="clarify-option"
                    disabled={streaming}
                    onClick={() => send(opt.query)}
                  >
                    <span className="clarify-opt-main">
                      <strong>{opt.label}</strong>
                      {opt.desc && <small>{opt.desc}</small>}
                    </span>
                    <ArrowUpRight size={15} className="clarify-opt-arrow" />
                  </button>
                ))}
              </div>
              {clarifyCard.hint && <p className="clarify-hint">{clarifyCard.hint}</p>}
            </div>
          ) : (
            <>
              <AnswerRenderer
                text={reply.text}
                citations={citations}
                onCitationClick={read}
                streaming={reply.streaming}
              />

              {!reply.streaming && wikiRefs.length > 0 && openWiki && (
                <div className="wiki-further" role="region" aria-label="延伸阅读：关联方法论百科">
                  <div className="wiki-further-head">
                    <BookMarked size={14} />
                    <span>延伸阅读：关联方法论百科</span>
                  </div>
                  <div className="wiki-further-grid">
                    {wikiRefs.map((w) => (
                      <button
                        type="button"
                        key={w.id}
                        className="wiki-further-card"
                        onClick={() => openWiki(w.id)}
                      >
                        <div className="wiki-further-top">
                          <span className={`wiki-kind-badge kind-${w.kind}`}>{w.kind_label || "方法论"}</span>
                          <span className="wiki-further-meta">
                            覆盖 {w.source_count || 0} 份原档 · {w.status === "verified" ? "已核验" : "待核实"}
                          </span>
                        </div>
                        <strong className="wiki-further-title">{w.title}</strong>
                        {w.summary && <p className="wiki-further-summary">{w.summary}</p>}
                        <span className="wiki-further-go">
                          阅读完整打法手册 <ArrowUpRight size={13} />
                        </span>
                      </button>
                    ))}
                  </div>
                </div>
              )}
            </>
          )}

          {followUps && (
            <div className="suggested">
              {["给我一段沟通话术", "帮我做一份复盘表"].map((prompt) => (
                <button type="button" key={prompt} onClick={() => send(question + " " + prompt)}>
                  <span>{prompt}</span>
                  <ArrowUpRight size={13} />
                </button>
              ))}
            </div>
          )}

          {!reply.streaming && (
            <div className="turn-actions">
              {!reply.error && (
                <>
                  <button
                    type="button"
                    className={copied === "body" ? "copied" : undefined}
                    onClick={() => copy(false)}
                  >
                    {copied === "body" ? <Check size={14} /> : <Copy size={14} />}
                    <span>{copied === "body" ? "已复制" : "复制回答"}</span>
                  </button>
                  <button
                    type="button"
                    className={copied === "all" ? "copied" : undefined}
                    onClick={() => copy(true)}
                  >
                    {copied === "all" ? <Check size={14} /> : <Files size={14} />}
                    <span>{copied === "all" ? "已复制" : "连同出处复制"}</span>
                  </button>
                </>
              )}
              <button type="button" onClick={() => send(question)} disabled={streaming}>
                <RefreshCw size={13.5} />
                <span>重新生成</span>
              </button>
            </div>
          )}
        </div>
      </div>
    </section>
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
  onOpenWikiPage,
  onNotify,
  onSwitchView,
}) {
  const stream = useRef(null);
  const active = messages.find((m) => m.id === selectedBriefId) || messages.at(-1);
  const home = !messages.length;

  useEffect(() => {
    const last = stream.current?.querySelector(".chat-turn:last-child");
    last?.scrollIntoView({ block: "start", behavior: "smooth" });
  }, [messages.length, streaming]);

  useEffect(() => {
    const close = (e) => {
      if (e.key === "Escape" && dossierOpen && window.innerWidth < 1024) onToggleDossier();
    };
    const desktop = window.matchMedia("(min-width: 1024px)");
    const switchLayout = (e) => {
      if (e.matches !== dossierOpen) onToggleDossier();
    };
    desktop.addEventListener("change", switchLayout);
    window.addEventListener("keydown", close);
    return () => {
      window.removeEventListener("keydown", close);
      desktop.removeEventListener("change", switchLayout);
    };
  }, [dossierOpen, onToggleDossier]);

  const composer = (
    <Composer
      home={home}
      streaming={streaming}
      draft={draftInput}
      setDraft={onDraftChange}
      send={onSend}
    />
  );

  if (home) {
    return <Home stats={stats} switchView={onSwitchView} send={onSend} composer={composer} />;
  }

  const activeCitationsCount = extractCitations(active?.text || "").length + (active?.materials?.length || 0);

  return (
    <div className="desk">
      <div className="conversation">
        <div className="thread" ref={stream}>
          <div className="chat-thread">
            {messages.map(
              (m, i) =>
                m.role === "assistant" && (
                  <Turn
                    key={m.id}
                    question={messages[i - 1]?.text}
                    reply={m}
                    send={onSend}
                    notify={onNotify}
                    selected={active?.id === m.id}
                    streaming={streaming}
                    panelOpen={dossierOpen}
                    showSources={() => {
                      onSelectBrief(m.id, true);
                      onDossierTabChange("sources");
                    }}
                    showTrace={() => {
                      onSelectBrief(m.id, true);
                      onDossierTabChange("trace");
                    }}
                    read={(id) => {
                      onSelectBrief(m.id);
                      onOpenCaseReader(id);
                    }}
                    openWiki={onOpenWikiPage}
                  />
                )
            )}
          </div>
        </div>
        <div className="composer-wrap">{composer}</div>
      </div>

      {dossierOpen && (
        <button
          type="button"
          aria-label="关闭侧栏遮罩"
          className="inspector-scrim"
          onClick={onToggleDossier}
        />
      )}

      <div className={`inspector${dossierOpen ? " pinned" : ""}`}>
        {!dossierOpen ? (
          <button
            type="button"
            className="inspector-grip"
            onClick={onToggleDossier}
            aria-label="展开检索与引用"
            title="展开检索与引用"
          >
            <Quote size={17} />
            <span>检索与引用</span>
            {activeCitationsCount > 0 && <em className="grip-badge">{activeCitationsCount}</em>}
          </button>
        ) : (
          <EvidenceDossier
            key={active?.id}
            onClose={onToggleDossier}
            brief={active}
            activeTab={dossierTab}
            onTabChange={onDossierTabChange}
            activeCaseId={activeCaseId}
            onSelectCaseId={onOpenCaseReader}
            onQuickAsk={(q) => {
              if (window.innerWidth < 1024) onToggleDossier();
              onSend(q);
            }}
          />
        )}
      </div>
    </div>
  );
}
