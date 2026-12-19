import { useEffect, useRef, useState } from "react";
import { Clock, LogOut, MessageSquare, Moon, Plus, Sun, Trash2, UserRound } from "lucide-react";
import mark from "../mark.svg";

const views = [
  ["briefing", "赋能工作台"],
  ["cases", "案例库"],
  ["materials", "物料库"],
];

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
}) {
  const [open, setOpen] = useState(false);
  const pop = useRef(null);
  useEffect(() => {
    const dismiss = (e) => {
      if (e.key === "Escape" || (e.type === "pointerdown" && !pop.current?.contains(e.target)))
        setOpen(false);
    };
    document.addEventListener("pointerdown", dismiss);
    document.addEventListener("keydown", dismiss);
    return () => {
      document.removeEventListener("pointerdown", dismiss);
      document.removeEventListener("keydown", dismiss);
    };
  }, []);
  function newChat() {
    onNewSession();
    onViewChange("briefing");
    setOpen(false);
  }
  const records = sessions.filter((s) => s.messages.length);
  return (
    <header className="mast">
      <button className="brand" disabled={streaming} onClick={newChat} aria-label="AM Copilot 首页">
        <img src={mark} alt="" width="54" height="32" />
        <span>AM Copilot</span>
      </button>
      <nav aria-label="工作台视图">
        {views.map(([id, label]) => (
          <button
            key={id}
            aria-current={activeView === id ? "page" : undefined}
            onClick={() => onViewChange(id)}
          >
            {label}
          </button>
        ))}
      </nav>
      <div className="mast-actions">
        <button aria-label="录入案例" onClick={onOpenAddCase}>
          <Plus size={23} />
          <span>录入案例</span>
        </button>
        <div className="history" ref={pop}>
          <button aria-expanded={open} aria-label="历史对话" onClick={() => setOpen(!open)}>
            <Clock size={21} />
            <span>历史对话</span>
          </button>
          {open && (
            <div className="history-pop animate-fade-in">
              <div className="history-heading">
                <h3>历史对话</h3>
                <button
                  aria-label="切换主题"
                  title={theme === "dark" ? "切换至浅色" : "切换至深色"}
                  onClick={onToggleTheme}
                >
                  {theme === "dark" ? <Sun size={17} /> : <Moon size={17} />}
                </button>
              </div>
              {!records.length && <p>还没有对话记录</p>}
              {records.map((s) => (
                <div key={s.id} className={activeSessionId === s.id ? "current" : ""}>
                  <button
                    disabled={streaming}
                    onClick={() => {
                      onSelectSession(s.id);
                      onViewChange("briefing");
                      setOpen(false);
                    }}
                  >
                    <span className="truncate">{s.title}</span>
                  </button>
                  <button disabled={streaming} aria-label="删除记录" onClick={() => onDeleteSession(s.id)}>
                    <Trash2 size={14} />
                  </button>
                </div>
              ))}
            </div>
          )}
        </div>
        <button className="new-chat" title="新建对话 (Ctrl+K)" disabled={streaming} onClick={newChat}>
          <MessageSquare size={21} />
          新建对话
        </button>
        {username && (
          <div className="account-actions">
            <span className="account-name" title={username}><UserRound /><span>{username}</span></span>
            <button type="button" aria-label="退出登录" title={username + " · 退出登录"} onClick={onLogout}>
              <LogOut /><span>退出</span>
            </button>
          </div>
        )}
      </div>
    </header>
  );
}
