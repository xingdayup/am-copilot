import { useEffect, useRef, useState } from "react";
import {
  Check,
  Copy,
  FileText,
  Files,
  Flag,
  Layers,
  MessageSquare,
  PanelRightOpen,
  RefreshCw,
  Scale,
  UserRoundPlus,
  Users,
} from "lucide-react";
import AnswerRenderer from "./AnswerRenderer";
import EvidenceDossier from "./EvidenceDossier";
import { scenarios } from "../data/presets";
import { copyText, extractCitations } from "../utils/parseAnswer";
import "./workspace.css";

const icons = [UserRoundPlus, Users, Flag, FileText, Scale, Layers];
const prompts = [
  [MessageSquare, "业务辅导", "如何辅导领导人解决"],
  [FileText, "案例提炼", "请从案例中提炼可借鉴的做法，主题是"],
  [Scale, "对比分析", "对比"],
  [Layers, "找物料", "帮我找内部物料，主题是"],
];

function Composer({ draft, setDraft, send, streaming, home }) {
  const input = useRef(null);
  const mode = Math.max(
    0,
    prompts.findIndex(([, , prefix]) => draft.startsWith(prefix)),
  );
  useEffect(() => {
    if (home) return;
    input.current.style.height = "auto";
    input.current.style.height = Math.min(input.current.scrollHeight, 120) + "px";
  }, [draft, home]);
  function submit(e) {
    e.preventDefault();
    if (streaming) return;
    if (!draft.trim()) return input.current.focus();
    send(draft.trim());
  }
  return (
    <form className={home ? "composer" : "composer follow"} onSubmit={submit}>
      {!home && <MessageSquare className="follow-mark" size={21} />}
      <textarea
        value={draft}
        ref={input}
        rows={home ? 3 : 1}
        aria-label="输入问题"
        placeholder={
          home ? "描述你遇到的业务难题，或输入想了解的领导人、案例、主题…" : "继续追问，或补充团队情况…"
        }
        onChange={(e) => setDraft(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) submit(e);
        }}
      />
      <div className="composer-tools">
        {home && (
          <div className="prompts" role="group" aria-label="提问类型">
            {prompts.map(([Icon, label, prefix], i) => (
              <button
                type="button"
                key={label}
                aria-pressed={mode === i}
                onClick={() => {
                  const current = prompts[mode][2];
                  const clean = draft.startsWith(current) ? draft.slice(current.length) : draft;
                  setDraft(prefix + clean);
                  input.current.focus();
                }}
              >
                <Icon size={21} />
                {label}
              </button>
            ))}
          </div>
        )}
        {home && <small>Enter 发送</small>}
        <button type="submit" className="send" disabled={streaming || (!home && !draft.trim())}>
          {home ? "提问" : "发送"}
        </button>
      </div>
    </form>
  );
}

function Home({ stats, switchView, composer, send }) {
  const [page, setPage] = useState(0);
  const items = scenarios(stats?.exampleNames).slice(page * 6, page * 6 + 6);
  return (
    <div className="landing">
      <div className="landing-inner">
        <section className="intro">
          <h1>案例提炼与业务赋能</h1>
          <p>从一线案例中提炼方法，获取辅导步骤、沟通话术和跟进建议。</p>
        </section>
        {composer}
        <section className="examples">
          <div className="example-title">
            <h2>常用场景</h2>
            <button onClick={() => setPage(1 - page)}>
              <RefreshCw size={19} />
              换一组
            </button>
          </div>
          <div className="scenarios">
            {items.map(([title, question], i) => {
              const Icon = icons[i];
              return (
                <button className="scenario" key={title} onClick={() => send(question)}>
                  <Icon size={33} strokeWidth={1.5} />
                  <strong>{title}</strong>
                  <p>{question}</p>
                </button>
              );
            })}
          </div>
        </section>
        {stats && (
          <footer className="knowledge">
            <button onClick={() => switchView("cases")}>{stats.cases.toLocaleString()} 篇案例</button>
            <span>{stats.experiences.toLocaleString()} 条经验</span>
            <button onClick={() => switchView("materials")}>{stats.materials.toLocaleString()} 份物料</button>
          </footer>
        )}
      </div>
    </div>
  );
}

function Turn({ question, reply, selected, showSources, read, streaming, send, notify, panelOpen }) {
  const [copied, setCopied] = useState("");
  const citations = extractCitations(reply.text);
  const steps = reply.trace?.steps || [];
  const generation = steps.find((s) => s.step === "generate")?.detail;
  const local = generation?.mode === "extractive";
  const followUps = generation?.coaching && !reply.streaming && !streaming && !/话术|复盘表/.test(question);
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
    <article>
      <h2>{question}</h2>
      <div className="doc-meta">
        <span>AM Copilot</span>
        {reply.streaming ? (
          <span aria-live="polite">
            {["正在理解问题", "正在查找相关资料", "正在整理回答"][Math.min(steps.length, 2)]}…
          </span>
        ) : (
          local && <span>基于本地资料</span>
        )}
        {!reply.error && !reply.streaming && (
          <button onClick={() => copy(false)} aria-label="复制正文" title="复制回答">
            {copied === "body" ? <Check size={19} /> : <Copy size={19} />}
          </button>
        )}
        {(!panelOpen || !selected) && (
          <button className="source-toggle" onClick={showSources} aria-label="查看参考资料">
            <PanelRightOpen size={17} />
            参考资料{citations.length ? " (" + citations.length + ")" : ""}
          </button>
        )}
      </div>
      {reply.streaming && <div className="rail-progress h-0.5" />}
      {reply.error ? (
        <p role="alert">{reply.text}</p>
      ) : (
        <AnswerRenderer text={reply.text} citations={citations} onCitationClick={read} />
      )}
      {followUps && (
        <div className="suggested">
          {["给我一段沟通话术", "帮我做一份复盘表"].map((prompt) => (
            <button key={prompt} onClick={() => send(question + " " + prompt)}>
              {prompt}
            </button>
          ))}
        </div>
      )}
      {!reply.streaming && (
        <div className="turn-actions">
          {!reply.error && (
            <>
              <button onClick={() => copy(false)}>
                {copied === "body" ? <Check size={15} /> : <Copy size={15} />}
                {copied === "body" ? "已复制" : "复制回答"}
              </button>
              <button onClick={() => copy(true)}>
                {copied === "all" ? <Check size={15} /> : <Files size={15} />}
                {copied === "all" ? "已复制" : "连同出处复制"}
              </button>
            </>
          )}
          <button onClick={() => send(question)} disabled={streaming}>
            <RefreshCw size={14} />
            重新生成
          </button>
        </div>
      )}
    </article>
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
  const stream = useRef(null);
  const active = messages.find((m) => m.id === selectedBriefId) || messages.at(-1);
  const home = !messages.length;
  useEffect(() => {
    const last = stream.current?.querySelector("article:last-child");
    last?.scrollIntoView({ block: "start" });
  }, [messages.length, streaming]);
  useEffect(() => {
    const close = (e) => {
      if (e.key === "Escape" && dossierOpen) onToggleDossier();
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
    <Composer home={home} streaming={streaming} draft={draftInput} setDraft={onDraftChange} send={onSend} />
  );
  if (home) return <Home stats={stats} switchView={onSwitchView} send={onSend} composer={composer} />;
  return (
    <div className="conversation">
      <div className="discussion">
        <div className="stream" ref={stream}>
          {messages.map(
            (m, i) =>
              m.role === "assistant" && (
                <Turn
                  key={m.id}
                  question={messages[i - 1]?.text}
                  reply={m}
                  send={onSend}
                  notify={onNotify}
                  selected={active.id === m.id}
                  streaming={streaming}
                  panelOpen={dossierOpen}
                  showSources={() => onSelectBrief(m.id, true)}
                  read={(id) => {
                    onSelectBrief(m.id);
                    onOpenCaseReader(id);
                  }}
                />
              ),
          )}
        </div>
        <div className="composer-wrap">{composer}</div>
      </div>
      {dossierOpen && (
        <>
          <button aria-label="关闭侧栏遮罩" className="scrim" onClick={onToggleDossier} />
          <div className="dossier">
            <EvidenceDossier
              key={active.id}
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
          </div>
        </>
      )}
    </div>
  );
}
