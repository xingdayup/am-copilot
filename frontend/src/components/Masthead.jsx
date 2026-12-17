import { useEffect, useRef, useState } from "react";
import {
  BookOpen,
  ChevronDown,
  FilePlus2,
  FolderKanban,
  History,
  Moon,
  Plus,
  Sun,
  Trash2,
  Compass,
} from "lucide-react";
import { INTENT_META } from "../data/presets";

const NAV_TABS = [
  { id: "briefing", label: "备课台", Icon: Compass },
  { id: "cases", label: "案例档案", Icon: BookOpen },
  { id: "materials", label: "物料库", Icon: FolderKanban },
];

export default function Masthead({
  activeView,
  onViewChange,
  stats,
  sessions,
  activeSessionId,
  onSelectSession,
  onNewSession,
  onDeleteSession,
  onOpenAddCase,
  theme,
  onToggleTheme,
  streaming,
}) {
  const [historyOpen, setHistoryOpen] = useState(false);
  const popRef = useRef(null);

  useEffect(() => {
    if (!historyOpen) return;
    function onDocClick(e) {
      if (popRef.current && !popRef.current.contains(e.target)) {
        setHistoryOpen(false);
      }
    }
    function onKey(e) {
      if (e.key === "Escape") setHistoryOpen(false);
    }
    document.addEventListener("mousedown", onDocClick);
    window.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDocClick);
      window.removeEventListener("keydown", onKey);
    };
  }, [historyOpen]);

  const activeIdx = Math.max(
    0,
    NAV_TABS.findIndex((t) => t.id === activeView)
  );

  return (
    <header
      className="h-14 shrink-0 px-4 sm:px-6 flex items-center justify-between gap-4 select-none z-30"
      style={{
        background: "var(--surface)",
        borderBottom: "1px solid var(--line)",
      }}
    >
      {/* Left: Architectural Monogram + Mode Switcher */}
      <div className="flex items-center gap-5 min-w-0">
        <button
          type="button"
          onClick={() => onViewChange("briefing")}
          className="flex items-center gap-2.5 shrink-0 text-left group"
        >
          <span
            className="w-8 h-8 rounded-[4px] grid place-items-center font-serif-display font-bold text-[12px] tracking-[0.06em]"
            style={{
              background: "var(--accent)",
              color: "var(--surface)",
            }}
          >
            AM
          </span>
          <div className="hidden sm:block leading-none">
            <div
              className="text-[13px] font-bold tracking-[0.08em] uppercase"
              style={{ color: "var(--ink)" }}
            >
              AM COPILOT
            </div>
            <div
              className="text-[10.5px] mt-1 tracking-[0.02em]"
              style={{ color: "var(--ink-3)" }}
            >
              安利一线战略备课台
            </div>
          </div>
        </button>

        <span
          className="hidden sm:block w-px h-5 shrink-0"
          style={{ background: "var(--line-strong)" }}
        />

        {/* 3 Workspace Mode Tabs with Sliding Bottom Rule */}
        <nav
          aria-label="工作台视图"
          className="relative flex items-stretch h-14"
        >
          {NAV_TABS.map((tab) => {
            const isActive = activeView === tab.id;
            const count =
              tab.id === "cases"
                ? stats?.cases
                : tab.id === "materials"
                  ? stats?.materials
                  : null;
            return (
              <button
                key={tab.id}
                type="button"
                onClick={() => onViewChange(tab.id)}
                className="relative px-3.5 sm:px-4 h-14 inline-flex items-center gap-2 text-[13.5px] transition-colors duration-150"
                style={{
                  color: isActive ? "var(--ink)" : "var(--ink-3)",
                  fontWeight: isActive ? 600 : 450,
                }}
                onMouseEnter={(e) => {
                  if (!isActive) e.currentTarget.style.color = "var(--ink-2)";
                }}
                onMouseLeave={(e) => {
                  if (!isActive) e.currentTarget.style.color = "var(--ink-3)";
                }}
              >
                <span>{tab.label}</span>
                {typeof count === "number" && (
                  <span
                    className="hidden md:inline font-mono text-[11px]"
                    style={{ color: isActive ? "var(--accent)" : "var(--ink-3)" }}
                  >
                    {count.toLocaleString()}
                  </span>
                )}
                {isActive && (
                  <span
                    className="absolute bottom-0 left-2 right-2 h-[2px] animate-fade-in"
                    style={{ background: "var(--accent)" }}
                  />
                )}
              </button>
            );
          })}
        </nav>
      </div>

      {/* Right: Session Archive Popover + Add Case + Theme */}
      <div className="flex items-center gap-2 shrink-0">
        {/* Session Popover */}
        <div className="relative" ref={popRef}>
          <button
            type="button"
            onClick={() => setHistoryOpen((v) => !v)}
            aria-expanded={historyOpen}
            className="pressable h-8 px-2.5 sm:px-3 rounded-[4px] text-[12.5px] font-medium inline-flex items-center gap-1.5"
            style={{
              background: historyOpen ? "var(--hover)" : "transparent",
              border: "1px solid var(--line)",
              color: "var(--ink-2)",
            }}
          >
            <History size={13.5} />
            <span className="hidden sm:inline">备课记录</span>
            <span
              className="font-mono text-[11px]"
              style={{ color: "var(--ink-3)" }}
            >
              {sessions.length}
            </span>
            <ChevronDown size={13} />
          </button>

          {historyOpen && (
            <div
              className="absolute right-0 mt-1.5 w-[310px] rounded-[6px] overflow-hidden animate-fade-up z-50"
              style={{
                background: "var(--surface)",
                border: "1px solid var(--line-strong)",
                boxShadow: "var(--shadow-md)",
              }}
            >
              <div
                className="px-3.5 py-2.5 flex items-center justify-between"
                style={{ borderBottom: "1px solid var(--line)", background: "var(--bg)" }}
              >
                <span className="text-[11.5px] font-semibold tracking-wide" style={{ color: "var(--ink-2)" }}>
                  本地备课档案
                </span>
                <button
                  type="button"
                  disabled={streaming}
                  onClick={() => {
                    onNewSession();
                    onViewChange("briefing");
                    setHistoryOpen(false);
                  }}
                  className="pressable inline-flex items-center gap-1 text-[12px] font-semibold px-2 py-0.5 rounded-[3px] disabled:opacity-40"
                  style={{
                    background: "var(--accent)",
                    color: "var(--surface)",
                  }}
                >
                  <Plus size={12} />
                  <span>新备课</span>
                </button>
              </div>

              <div className="max-h-[320px] overflow-y-auto divide-y" style={{ borderColor: "var(--line)" }}>
                {sessions.map((s) => {
                  const active = s.id === activeSessionId;
                  const turns = s.messages.filter((m) => m.role === "user").length;
                  const intent = s.lastIntent ? INTENT_META[s.lastIntent] : null;
                  return (
                    <div
                      key={s.id}
                      className="group flex items-center justify-between gap-2 px-3.5 py-2.5 transition-colors duration-150"
                      style={{
                        background: active ? "var(--accent-soft)" : "transparent",
                        borderColor: "var(--line)",
                      }}
                    >
                      <button
                        type="button"
                        onClick={() => {
                          onSelectSession(s.id);
                          onViewChange("briefing");
                          setHistoryOpen(false);
                        }}
                        className="min-w-0 flex-1 text-left"
                      >
                        <div
                          className="text-[13px] truncate"
                          style={{
                            color: active ? "var(--accent)" : "var(--ink)",
                            fontWeight: active ? 600 : 450,
                          }}
                        >
                          {s.title}
                        </div>
                        <div className="text-[11px] font-mono mt-0.5" style={{ color: "var(--ink-3)" }}>
                          {turns > 0 ? `${turns} 份简报` : "空白"}
                          {intent ? ` · ${intent.label}` : ""}
                        </div>
                      </button>

                      {sessions.length > 1 && (
                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            onDeleteSession(s.id);
                          }}
                          title="删除记录"
                          className="opacity-0 group-hover:opacity-100 w-6 h-6 rounded-[3px] grid place-items-center transition-opacity"
                          style={{ color: "var(--ink-3)" }}
                        >
                          <Trash2 size={12.5} />
                        </button>
                      )}
                    </div>
                  );
                })}
              </div>
            </div>
          )}
        </div>

        {/* New Brief quick button */}
        <button
          type="button"
          disabled={streaming}
          onClick={() => {
            onNewSession();
            onViewChange("briefing");
          }}
          title="新建备课 (Ctrl+K)"
          className="pressable h-8 px-2.5 rounded-[4px] text-[12.5px] font-medium inline-flex items-center gap-1.5 disabled:opacity-40"
          style={{
            background: "transparent",
            border: "1px solid var(--line)",
            color: "var(--ink)",
          }}
          onMouseEnter={(e) => {
            e.currentTarget.style.background = "var(--hover)";
          }}
          onMouseLeave={(e) => {
            e.currentTarget.style.background = "transparent";
          }}
        >
          <Plus size={13.5} />
          <span className="hidden md:inline">新备课</span>
        </button>

        {/* Primary CTA: Add Case */}
        <button
          type="button"
          onClick={onOpenAddCase}
          className="pressable h-8 px-3 rounded-[4px] text-[12.5px] font-semibold inline-flex items-center gap-1.5"
          style={{
            background: "var(--accent)",
            color: "var(--surface)",
          }}
          onMouseEnter={(e) => {
            e.currentTarget.style.background = "var(--accent-hover)";
          }}
          onMouseLeave={(e) => {
            e.currentTarget.style.background = "var(--accent)";
          }}
        >
          <FilePlus2 size={13.5} />
          <span>录入案例</span>
        </button>

        {/* Theme Switch */}
        <button
          type="button"
          onClick={onToggleTheme}
          title={theme === "dark" ? "切换至浅色纸面" : "切换至深色石墨"}
          aria-label="切换主题"
          className="pressable w-8 h-8 rounded-[4px] grid place-items-center"
          style={{
            border: "1px solid var(--line)",
            color: "var(--ink-2)",
          }}
          onMouseEnter={(e) => {
            e.currentTarget.style.background = "var(--hover)";
            e.currentTarget.style.color = "var(--ink)";
          }}
          onMouseLeave={(e) => {
            e.currentTarget.style.background = "transparent";
            e.currentTarget.style.color = "var(--ink-2)";
          }}
        >
          {theme === "dark" ? <Sun size={14.5} /> : <Moon size={14.5} />}
        </button>
      </div>
    </header>
  );
}
