import { useEffect, useState } from "react";
import {
  BookMarked,
  BookOpen,
  FilePlus2,
  Layers,
  LogOut,
  MessageSquare,
  Moon,
  PanelLeft,
  Plus,
  Sun,
  Trash2,
  X,
} from "lucide-react";
import amwayLogo from "../assets/amway-logo.png";

const views = [
  ["briefing", "赋能工作台", MessageSquare],
  ["wiki", "方法论百科", BookMarked],
  ["cases", "案例库", BookOpen],
  ["materials", "物料库", Layers],
];

const viewTitles = {
  briefing: "赋能工作台",
  wiki: "方法论百科",
  cases: "案例库",
  materials: "物料库",
};

export default function Masthead({
  username,
  onLogout,
  activeView,
  onViewChange,
  sessions,
  activeSessionId,
  onSelectSession,
  onNewSession,
  onDeleteSession,
  onOpenAddCase,
  theme,
  onToggleTheme,
  streaming,
  isHome,
}) {
  const [railOpen, setRailOpen] = useState(false);

  useEffect(() => {
    if (!railOpen) return;
    const onKey = (e) => {
      if (e.key === "Escape") setRailOpen(false);
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [railOpen]);

  function handleNewChat() {
    onNewSession();
    onViewChange("briefing");
    setRailOpen(false);
  }

  function handleNav(viewId) {
    onViewChange(viewId);
    setRailOpen(false);
  }

  const records = sessions.filter((s) => s.messages.length);
  const avatarText = username ? username.slice(0, 2).toUpperCase() : "AM";

  return (
    <>
      <header className={`topbar${isHome ? " topbar-home" : ""}`}>
        <div className="topbar-left">
          <button
            type="button"
            className="topbar-icon"
            aria-label="打开导航"
            aria-expanded={railOpen}
            title="导航菜单"
            onClick={() => setRailOpen(true)}
          >
            <PanelLeft />
          </button>

          {!isHome && (
            <div className="topbar-context">
              <span className="topbar-title">{viewTitles[activeView] || "赋能工作台"}</span>
              {activeView === "briefing" && (
                <button
                  type="button"
                  className="topbar-pill"
                  disabled={streaming}
                  onClick={handleNewChat}
                  title="新建对话 (Ctrl+K)"
                >
                  <Plus size={14} />
                  <span>新建对话</span>
                </button>
              )}
            </div>
          )}
        </div>

        <div className="topbar-right">
          <button
            type="button"
            className="topbar-icon"
            aria-label="切换主题"
            title={theme === "dark" ? "切换至浅色模式" : "切换至深色模式"}
            onClick={onToggleTheme}
          >
            {theme === "dark" ? <Sun /> : <Moon />}
          </button>
          <button
            type="button"
            className="topbar-brand"
            disabled={streaming}
            onClick={handleNewChat}
            aria-label="AM Copilot 首页"
            title="返回 AM Copilot 首页"
          >
            <img className="brand-logo" src={amwayLogo} alt="安利 Amway" />
          </button>
        </div>
      </header>

      <div
        className={`rail-scrim${railOpen ? " open" : ""}`}
        aria-hidden={!railOpen}
        onClick={() => setRailOpen(false)}
      />

      <aside className={`rail${railOpen ? " open" : ""}`} aria-label="主导航">
        <div className="rail-head">
          <img className="brand-logo" src={amwayLogo} alt="安利" />
          <strong>AM Copilot</strong>
          <button
            type="button"
            className="rail-close"
            onClick={() => setRailOpen(false)}
            aria-label="关闭导航"
          >
            <X />
          </button>
        </div>

        <nav className="rail-nav" aria-label="工作台视图">
          <button
            type="button"
            className="rail-btn rail-new"
            disabled={streaming}
            onClick={handleNewChat}
            title="新建对话 (Ctrl+K)"
          >
            <span className="nav-ico">
              <Plus />
            </span>
            <span>新建对话</span>
          </button>

          {views.map(([id, label, Icon]) => (
            <button
              key={id}
              type="button"
              className="rail-btn"
              aria-current={activeView === id ? "page" : undefined}
              onClick={() => handleNav(id)}
            >
              <span className="nav-ico">
                <Icon />
              </span>
              <span>{label}</span>
            </button>
          ))}

          <button
            type="button"
            className="rail-btn"
            onClick={() => {
              setRailOpen(false);
              onOpenAddCase();
            }}
          >
            <span className="nav-ico">
              <FilePlus2 />
            </span>
            <span>录入案例</span>
          </button>
        </nav>

        <hr className="rail-divider" />

        <section className="rail-recent" aria-label="最近问答">
          <p className="rail-section-label">最近问答</p>
          {!records.length ? (
            <div className="rail-empty">还没有对话记录</div>
          ) : (
            <div className="rail-recent-list">
              {records.map((s) => (
                <div
                  key={s.id}
                  className={`rail-recent-row${activeSessionId === s.id && activeView === "briefing" ? " active" : ""}`}
                >
                  <button
                    type="button"
                    className="rail-recent-item"
                    disabled={streaming}
                    title={s.title}
                    onClick={() => {
                      onSelectSession(s.id);
                      onViewChange("briefing");
                      setRailOpen(false);
                    }}
                  >
                    <MessageSquare size={15} className="shrink-0 opacity-65" />
                    <span className="truncate">{s.title}</span>
                  </button>
                  <button
                    type="button"
                    className="rail-recent-del"
                    disabled={streaming}
                    aria-label="删除记录"
                    title="删除对话"
                    onClick={() => onDeleteSession(s.id)}
                  >
                    <Trash2 size={14} />
                  </button>
                </div>
              ))}
            </div>
          )}
        </section>

        <div className="rail-profile">
          <div className="rail-profile-user">
            <span className="rail-avatar">{avatarText}</span>
            <div className="min-w-0 flex-1">
              <div className="rail-username truncate">{username || "AM 顾问"}</div>
              <small className="rail-role">{username ? "内部工作台已登录" : "离线备课模式"}</small>
            </div>
          </div>

          <div className="rail-profile-actions">
            <button
              type="button"
              className="rail-icon-btn"
              aria-label="切换主题"
              title={theme === "dark" ? "切换至浅色" : "切换至深色"}
              onClick={onToggleTheme}
            >
              {theme === "dark" ? <Sun size={17} /> : <Moon size={17} />}
            </button>
            {username && (
              <button
                type="button"
                className="rail-icon-btn rail-logout"
                aria-label="退出登录"
                title="退出登录"
                onClick={() => {
                  setRailOpen(false);
                  onLogout();
                }}
              >
                <LogOut size={17} />
              </button>
            )}
          </div>
        </div>
      </aside>
    </>
  );
}
