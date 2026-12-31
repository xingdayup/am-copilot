import { useEffect, useMemo, useRef, useState } from "react";
import Masthead from "./components/Masthead";
import BriefingDesk from "./components/BriefingDesk";
import CaseArchiveView from "./components/CaseArchiveView";
import MaterialLibraryView from "./components/MaterialLibraryView";
import WikiLibraryView from "./components/WikiLibraryView";
import AddCaseDrawer from "./components/AddCaseDrawer";
import Toast from "./components/Toast";
import { addCase, fetchCases, fetchStats, sendChatStream } from "./api";

const STORAGE_SESSIONS_KEY = "am_copilot_dossiers_v3";
const STORAGE_THEME_KEY = "am_copilot_theme_v2";

function createBlankSession() {
  return {
    id: `sess_${Date.now()}_${Math.random().toString(36).slice(2, 7)}`,
    title: "新对话",
    conversationId: null,
    lastIntent: null,
    messages: [],
    createdAt: Date.now(),
  };
}

function loadInitialSessions() {
  try {
    const raw = localStorage.getItem(STORAGE_SESSIONS_KEY);
    if (!raw) return [createBlankSession()];
    const parsed = JSON.parse(raw);
    if (Array.isArray(parsed) && parsed.length > 0) {
      return parsed.map((s) => ({
        ...s,
        messages: (s.messages || []).map((m) => ({ ...m, streaming: false })),
      }));
    }
  } catch {
    // ignore
  }
  return [createBlankSession()];
}

export default function App({ username, onLogout }) {
  const [activeView, setActiveView] = useState("briefing"); // briefing | wiki | cases | materials
  const [activeWikiId, setActiveWikiId] = useState(null);
  const [stats, setStats] = useState(null);
  const [sessions, setSessions] = useState(loadInitialSessions);
  const [activeSessionId, setActiveSessionId] = useState(null);
  const [selectedBriefId, setSelectedBriefId] = useState(null);
  const [dossierOpen, setDossierOpen] = useState(() =>
    typeof window !== "undefined" ? window.innerWidth >= 1024 : true
  );
  const [dossierTab, setDossierTab] = useState("sources"); // reader | sources | trace
  const [activeCaseId, setActiveCaseId] = useState(null);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [streaming, setStreaming] = useState(false);

  // 切换视图时自动退出「录入案例」整页，避免被遮罩锁住
  useEffect(() => {
    setDrawerOpen(false);
  }, [activeView]);
  const [draftInput, setDraftInput] = useState("");
  const [toast, setToast] = useState(null);
  const [theme, setTheme] = useState(() => {
    try {
      return localStorage.getItem(STORAGE_THEME_KEY) || "light";
    } catch {
      return "light";
    }
  });

  const msgIdRef = useRef(Date.now());
  const toastTimerRef = useRef(null);

  const activeSession = useMemo(() => {
    return sessions.find((s) => s.id === activeSessionId) || sessions[0];
  }, [sessions, activeSessionId]);

  useEffect(() => {
    if (activeSession && activeSession.id !== activeSessionId) {
      setActiveSessionId(activeSession.id);
    }
  }, [activeSession, activeSessionId]);

  // Fetch real DB stats
  function refreshStats() {
    Promise.all([fetchStats(), fetchCases({ limit: 30, topic: "读书会" }).catch(() => ({ items: [] }))])
      .then(([data, cases]) => {
        const names = cases.items.filter((row) => row.has_full_text && /^[一-龥]{2,4}$/.test(row.leader || ""))
          .map((row) => row.leader);
        setStats({ ...data, exampleNames: [...new Set(names)].slice(0, 2) });
      })
      .catch(() => {});
  }

  useEffect(() => {
    refreshStats();
  }, []);

  useEffect(() => {
    document.documentElement.setAttribute("data-theme", theme);
    try {
      localStorage.setItem(STORAGE_THEME_KEY, theme);
    } catch {
      // ignore
    }
  }, [theme]);

  useEffect(() => {
    if (streaming) return;
    try {
      localStorage.setItem(STORAGE_SESSIONS_KEY, JSON.stringify(sessions.slice(0, 20)));
    } catch {
      // ignore
    }
  }, [sessions, streaming]);

  useEffect(() => {
    setDossierTab("sources");
    setActiveCaseId(null);
    setDraftInput("");
    if (window.innerWidth < 1024) setDossierOpen(false);
    const assistants = (activeSession?.messages || []).filter((m) => m.role === "assistant");
    if (assistants.length > 0) {
      setSelectedBriefId(assistants[assistants.length - 1].id);
    } else {
      setSelectedBriefId(null);
      setActiveCaseId(null);
    }
  }, [activeSession?.id]);

  // Global shortcut Ctrl+K / Cmd+K
  useEffect(() => {
    function onKeyDown(e) {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        if (!streaming) {
          handleNewSession();
          setActiveView("briefing");
        }
      }
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [streaming, sessions]);

  function notify(message, type = "success") {
    setToast({ message, type });
    clearTimeout(toastTimerRef.current);
    toastTimerRef.current = setTimeout(() => setToast(null), 2400);
  }

  function updateSession(sessionId, updater) {
    setSessions((prev) => prev.map((s) => (s.id === sessionId ? updater(s) : s)));
  }

  function handleNewSession() {
    if (streaming) {
      notify("请等待当前回答生成完成", "info");
      return;
    }
    setDraftInput("");
    const empty = sessions.find((s) => s.messages.length === 0);
    if (empty) {
      setActiveSessionId(empty.id);
      setSelectedBriefId(null);
      setActiveCaseId(null);
      return;
    }
    const fresh = createBlankSession();
    setSessions((prev) => [fresh, ...prev]);
    setActiveSessionId(fresh.id);
    setSelectedBriefId(null);
    setActiveCaseId(null);
  }

  function handleDeleteSession(sessionId) {
    if (streaming && sessionId === activeSession.id) return;
    setSessions((prev) => {
      const next = prev.filter((s) => s.id !== sessionId);
      return next.length > 0 ? next : [createBlankSession()];
    });
  }

  async function handleSend(text) {
    if (!text?.trim() || streaming) return;
    setDrawerOpen(false);
    setActiveView("briefing");

    const sessionId = activeSession.id;
    const convId = activeSession.conversationId;
    const now = Date.now();
    const userMsgId = ++msgIdRef.current;
    const assistantMsgId = ++msgIdRef.current;

    const cleanTitle =
      activeSession.messages.length === 0
        ? text.trim().slice(0, 22) + (text.trim().length > 22 ? "…" : "")
        : activeSession.title;

    updateSession(sessionId, (s) => ({
      ...s,
      title: cleanTitle,
      messages: [
        ...s.messages,
        { id: userMsgId, role: "user", text: text.trim(), createdAt: now },
        {
          id: assistantMsgId,
          role: "assistant",
          text: "",
          streaming: true,
          error: false,
          startedAt: now,
          finishedAt: null,
          trace: { steps: [] },
          caseMeta: [],
          materials: [],
          wikiRefs: [],
          filterNote: "",
          boundaryNotice: "",
          clarifyCard: null,
        },
      ],
    }));

    setSelectedBriefId(assistantMsgId);
    setActiveCaseId(null);
    setDossierTab("sources");
    setDraftInput("");
    setStreaming(true);

    const patchAssistant = (patchFn) => {
      updateSession(sessionId, (s) => ({
        ...s,
        messages: s.messages.map((m) => (m.id === assistantMsgId ? patchFn(m) : m)),
      }));
    };

    try {
      await sendChatStream(text.trim(), convId, {
        step: (payload) => {
          if (payload.step === "diagnose" && payload.detail?.intent) {
            updateSession(sessionId, (s) => ({ ...s, lastIntent: payload.detail.intent }));
          }
          patchAssistant((m) => ({
            ...m,
            caseMeta: payload.case_meta ?? m.caseMeta,
            materials: payload.materials ?? m.materials,
            wikiRefs: payload.wiki_refs ?? m.wikiRefs,
            filterNote: payload.filter_note ?? m.filterNote,
            boundaryNotice: payload.boundary_notice ?? m.boundaryNotice,
            clarifyCard: payload.clarify_card ?? m.clarifyCard,
            trace: {
              ...(m.trace || {}),
              steps: [...((m.trace || {}).steps || []), { step: payload.step, detail: payload.detail }],
            },
          }));
        },
        token: (payload) => {
          patchAssistant((m) => ({
            ...m,
            text: m.text + (payload.text || ""),
          }));
        },
        done: (payload) => {
          if (payload.conversation_id) {
            updateSession(sessionId, (s) => ({ ...s, conversationId: payload.conversation_id }));
          }
          patchAssistant((m) => ({
            ...m,
            streaming: false,
            finishedAt: Date.now(),
            caseMeta: payload.case_meta ?? m.caseMeta,
            materials: payload.materials ?? m.materials,
            wikiRefs: payload.wiki_refs ?? m.wikiRefs,
            filterNote: payload.filter_note ?? m.filterNote,
            boundaryNotice: payload.boundary_notice ?? m.boundaryNotice,
            clarifyCard: payload.clarify_card ?? m.clarifyCard,
            trace: {
              ...(m.trace || {}),
              ...(payload.trace || {}),
            },
          }));
        },
        error: (payload) => {
          patchAssistant((m) => ({
            ...m,
            text: payload.message || "检索服务返回异常",
            error: true,
            streaming: false,
            finishedAt: Date.now(),
          }));
        },
      });

      patchAssistant((m) =>
        m.streaming ? { ...m, streaming: false, finishedAt: Date.now() } : m
      );
    } catch (e) {
      patchAssistant((m) => ({
        ...m,
        text: e?.message || "网络连接异常，请确认后端服务已启动。",
        error: true,
        streaming: false,
        finishedAt: Date.now(),
      }));
    } finally {
      setStreaming(false);
    }
  }

  async function handleAddCase(rawText, mediaToken = null) {
    const res = await addCase(rawText, mediaToken);
    if (!res || !res.case_id) {
      throw new Error("案例入库返回异常");
    }
    refreshStats();
    notify(`案例 ${res.case_id} 已入库，可即时检索`);
    return res;
  }

  function handleOpenCaseReader(caseId) {
    setActiveCaseId(caseId);
    setDossierTab("reader");
    setDossierOpen(true);
  }

  function handleOpenWikiPage(pageId) {
    setActiveWikiId(pageId);
    setActiveView("wiki");
  }

  const isHome = activeView === "briefing" && (activeSession?.messages || []).length === 0;

  useEffect(() => {
    document.body.classList.toggle("brand-pattern", isHome);
    return () => document.body.classList.remove("brand-pattern");
  }, [isHome]);

  return (
    <div className="app-shell">
      <Masthead
        username={username}
        onLogout={onLogout}
        activeView={activeView}
        onViewChange={(view) => {
          setDrawerOpen(false);
          setActiveView(view);
        }}
        sessions={sessions}
        activeSessionId={activeSession?.id}
        onSelectSession={(id) => {
          if (!streaming) {
            setDrawerOpen(false);
            setActiveSessionId(id);
          }
        }}
        onNewSession={() => {
          setDrawerOpen(false);
          handleNewSession();
        }}
        onDeleteSession={handleDeleteSession}
        onOpenAddCase={() => setDrawerOpen(true)}
        theme={theme}
        onToggleTheme={() => setTheme((t) => (t === "dark" ? "light" : "dark"))}
        streaming={streaming}
        isHome={isHome}
      />

      <main className="app-main">
        <AddCaseDrawer
          open={drawerOpen}
          onClose={() => setDrawerOpen(false)}
          onSubmit={handleAddCase}
          onSearchNewCase={(q) => handleSend(q)}
        />

        {!drawerOpen && activeView === "briefing" && (
          <BriefingDesk
            key={activeSession.id}
            stats={stats}
            messages={activeSession?.messages || []}
            streaming={streaming}
            draftInput={draftInput}
            onDraftChange={setDraftInput}
            onSend={handleSend}
            selectedBriefId={selectedBriefId}
            onSelectBrief={(id, openDossier = false) => {
              setSelectedBriefId(id);
              if (id !== selectedBriefId) {
                setDossierTab("sources");
                setActiveCaseId(null);
              }
              if (openDossier) setDossierOpen(true);
            }}
            dossierOpen={dossierOpen}
            onToggleDossier={() => setDossierOpen((v) => !v)}
            dossierTab={dossierTab}
            onDossierTabChange={setDossierTab}
            activeCaseId={activeCaseId}
            onOpenCaseReader={handleOpenCaseReader}
            onOpenWikiPage={handleOpenWikiPage}
            onNotify={notify}
            onSwitchView={(view) => {
              setDrawerOpen(false);
              setActiveView(view);
            }}
          />
        )}

        {!drawerOpen && activeView === "wiki" && (
          <WikiLibraryView
            initialPageId={activeWikiId}
            onClearInitialPage={() => setActiveWikiId(null)}
            onAskAboutWiki={(q) => handleSend(q)}
            onNotify={notify}
            onStatsChange={refreshStats}
          />
        )}

        {!drawerOpen && activeView === "cases" && (
          <CaseArchiveView
            onAskAboutCase={(q) => {
              handleSend(q);
            }}
            onOpenAddCase={() => setDrawerOpen(true)}
          />
        )}

        {!drawerOpen && activeView === "materials" && (
          <MaterialLibraryView
            onAskAboutMaterial={(q) => {
              handleSend(q);
            }}
          />
        )}
      </main>

      <Toast toast={toast} />
    </div>
  );
}
