import { useEffect, useState } from "react";
import { AlertCircle, CheckCircle2, FilePlus2, Search, Wand2, X } from "lucide-react";
import { previewCase } from "../api";
import { SAMPLE_CASE_TEXT } from "../data/presets";

const MIN_CHARS = 50;

export default function AddCaseDrawer({ open, onClose, onSubmit, onSearchNewCase }) {
  const [text, setText] = useState("");
  const [status, setStatus] = useState("idle"); // idle | parsing | done | error
  const [errorMsg, setErrorMsg] = useState("");
  const [result, setResult] = useState(null);
  const [profile, setProfile] = useState(null);

  useEffect(() => {
    if (!open) return;
    const onKey = (e) => {
      if (e.key === "Escape" && status !== "parsing") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, status, onClose]);

  if (!open) return null;

  const trimmedLen = text.trim().length;
  const readyPct = Math.min(100, Math.round((trimmedLen / MIN_CHARS) * 100));
  const isReady = trimmedLen >= MIN_CHARS;

  async function handleParse() {
    if (!isReady || status === "parsing") return;
    setStatus("parsing");
    setErrorMsg("");
    try {
      if (status !== "review") {
        setProfile(await previewCase(text));
        setStatus("review");
        return;
      }
      const res = await onSubmit(text);
      setResult(res?.parsed || { case_id: res?.case_id });
      setStatus("done");
    } catch (e) {
      setErrorMsg(e?.message || "解析入库失败，请检查文本后重试。");
      setStatus("error");
    }
  }

  function handleReset() {
    setText("");
    setStatus("idle");
    setResult(null);
    setErrorMsg("");
  }

  return (
    <div
      className="fixed inset-0 z-50 flex justify-end animate-fade-in"
      style={{
        background: "oklch(0.14 0.01 240 / 0.36)",
        backdropFilter: "blur(2px)",
      }}
      onClick={() => {
        if (status !== "parsing") onClose();
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label="录入新案例"
        onClick={(e) => e.stopPropagation()}
        className="w-full max-w-[540px] h-full flex flex-col animate-drawer-in"
        style={{
          background: "var(--surface)",
          borderLeft: "1px solid var(--line-strong)",
          boxShadow: "var(--shadow-drawer)",
        }}
      >
        <div
          className="h-14 shrink-0 px-6 flex items-center justify-between"
          style={{ borderBottom: "1px solid var(--line)" }}
        >
          <div className="flex items-center gap-2.5">
            <FilePlus2 size={16} style={{ color: "var(--accent)" }} />
            <h2 className="font-serif-display text-[16px] font-bold" style={{ color: "var(--ink)" }}>
              录入一线新案例
            </h2>
          </div>

          <button
            type="button"
            disabled={status === "parsing"}
            onClick={onClose}
            aria-label="关闭"
            className="pressable w-8 h-8 rounded-[4px] grid place-items-center disabled:opacity-40"
            style={{ color: "var(--ink-3)" }}
          >
            <X size={16} />
          </button>
        </div>

        <div className="flex-1 min-h-0 overflow-y-auto p-6 space-y-5">
          <p className="text-[13.5px] leading-relaxed" style={{ color: "var(--ink-2)" }}>
            粘贴访谈记录、AM 复盘稿或 ABO 经验文字。预览时只在本地解析。确认后写入案例并更新索引，在线模式会请求模型服务。
          </p>

          {status !== "done" ? (
            <>
              <div>
                <div className="flex items-center justify-between mb-2">
                  <label htmlFor="case-raw-input" className="text-[12.5px] font-semibold" style={{ color: "var(--ink)" }}>
                    案例原文
                  </label>
                  <button
                    type="button"
                    disabled={status === "parsing"}
                    onClick={() => {
                      setText(SAMPLE_CASE_TEXT);
                      setErrorMsg("");
                      setStatus("idle");
                    }}
                    className="pressable inline-flex items-center gap-1.5 text-[12px] font-medium px-2.5 py-1 rounded-[3px] disabled:opacity-40"
                    style={{
                      background: "var(--accent-soft)",
                      color: "var(--accent)",
                    }}
                  >
                    <Wand2 size={12.5} />
                    <span>填入示例复盘稿</span>
                  </button>
                </div>

                <textarea
                  id="case-raw-input"
                  value={text}
                  onChange={(e) => {
                    setText(e.target.value);
                    setStatus("idle");
                  }}
                  disabled={status === "parsing"}
                  placeholder="建议首行写标题，包含领导人姓名、核心业务痛点与具体赋能动作（≥ 50 字）..."
                  className="w-full h-64 rounded-[4px] p-3.5 text-[13.5px] leading-relaxed resize-none outline-none"
                  style={{
                    background: "var(--bg)",
                    border: "1px solid var(--line-strong)",
                    color: "var(--ink)",
                  }}
                />

                <div className="mt-2.5 flex items-center justify-between gap-3">
                  <div className="flex-1 h-[3px] overflow-hidden" style={{ background: "var(--line)" }}>
                    <div
                      className="h-full transition-all duration-200"
                      style={{
                        width: `${readyPct}%`,
                        background: isReady ? "var(--ok)" : "var(--brass)",
                      }}
                    />
                  </div>
                  <span
                    className="font-mono text-[11.5px] shrink-0"
                    style={{ color: isReady ? "var(--ok)" : "var(--ink-3)" }}
                  >
                    {trimmedLen} 字 {isReady ? "· 已达标" : `/ 需 ≥ ${MIN_CHARS} 字`}
                  </span>
                </div>
              </div>

              {status === "review" && (
                <section className="rounded p-4 space-y-2 text-sm" style={{background:"var(--bg-band)"}}>
                  <h3 className="font-semibold">确认入库信息</h3>
                  <p>{profile.title || "未识别标题"}</p>
                  <p>{[profile.leader || "未署名", profile.city || "属地未注明",
                    profile.city_tier || "城市级别未注明", profile.rank_current || "职级未注明"].join(" · ")}</p>
                  <p className="text-xs leading-5">请核对原文和授权范围。修改原文后需重新预览。建议在前 200 字单独列出姓名、属地、城市级别和 PF 年度职级。</p>
                </section>
              )}
              {status === "parsing" && <p role="status">正在处理，请等待结果…</p>}

              {status === "error" && (
                <div
                  className="rounded-[4px] p-3.5 text-[13px] flex items-start gap-2.5"
                  style={{
                    background: "var(--danger-soft)",
                    border: "1px solid var(--danger)",
                    color: "var(--danger)",
                  }}
                >
                  <AlertCircle size={15} className="shrink-0 mt-0.5" />
                  <span>{errorMsg}</span>
                </div>
              )}
            </>
          ) : (
            <div
              className="rounded-[4px] p-5 space-y-4 animate-fade-up"
              style={{
                background: "var(--ok-soft)",
                border: "1px solid var(--accent-line)",
              }}
            >
              <div className="flex items-center gap-2.5">
                <CheckCircle2 size={18} style={{ color: "var(--ok)" }} />
                <div>
                  <div className="text-[14.5px] font-semibold" style={{ color: "var(--ink)" }}>
                    案例已完成入库与索引更新
                  </div>
                  <div className="text-[12px]" style={{ color: "var(--ink-2)" }}>
                    现已可在赋能工作台与案例档案中即时检索
                  </div>
                </div>
              </div>

              <div
                className="rounded-[4px] p-4 space-y-2 text-[13px]"
                style={{ background: "var(--surface)", border: "1px solid var(--line)" }}
              >
                <div className="flex justify-between">
                  <span style={{ color: "var(--ink-3)" }}>案例编号</span>
                  <span className="font-mono font-bold" style={{ color: "var(--accent)" }}>
                    {result?.case_id}
                  </span>
                </div>
                <div className="flex justify-between gap-4">
                  <span style={{ color: "var(--ink-3)" }}>识别标题</span>
                  <span className="font-medium text-right truncate" style={{ color: "var(--ink)" }}>
                    {result?.title || "(未识别)"}
                  </span>
                </div>
                <div className="flex justify-between">
                  <span style={{ color: "var(--ink-3)" }}>关联领导人</span>
                  <span className="font-medium" style={{ color: "var(--ink)" }}>
                    {result?.leader || "(未识别)"}
                  </span>
                </div>
                <div className="flex justify-between">
                  <span style={{ color: "var(--ink-3)" }}>抽取经验</span>
                  <span className="font-mono font-semibold" style={{ color: "var(--ok)" }}>
                    {result?.experiences ?? 0} 条
                  </span>
                </div>
              </div>

              <button
                type="button"
                onClick={() => {
                  const target = result?.leader
                    ? `请总结${result.leader}（${result.case_id}）的案例经验与 AM 赋能做法`
                    : `请检索案例 ${result?.case_id} 的核心可借鉴做法`;
                  onSearchNewCase?.(target);
                  handleReset();
                  onClose();
                }}
                className="pressable w-full h-9 rounded-[4px] text-[13px] font-semibold inline-flex items-center justify-center gap-2"
                style={{
                  background: "var(--accent)",
                  color: "var(--surface)",
                }}
              >
                <Search size={14} />
                <span>立即在赋能工作台检索此案例</span>
              </button>
            </div>
          )}
        </div>

        <div
          className="shrink-0 px-6 py-4 flex items-center justify-between gap-3"
          style={{
            borderTop: "1px solid var(--line)",
            background: "var(--bg)",
          }}
        >
          {status === "done" ? (
            <>
              <button
                type="button"
                onClick={handleReset}
                className="pressable h-9 px-4 rounded-[4px] text-[13px] font-medium"
                style={{
                  background: "var(--surface)",
                  border: "1px solid var(--line-strong)",
                  color: "var(--ink)",
                }}
              >
                继续录入下一篇
              </button>
              <button
                type="button"
                onClick={() => {
                  handleReset();
                  onClose();
                }}
                className="pressable h-9 px-4 rounded-[4px] text-[13px] font-semibold"
                style={{ background: "var(--ink)", color: "var(--surface)" }}
              >
                完成
              </button>
            </>
          ) : (
            <>
              <button
                type="button"
                disabled={status === "parsing"}
                onClick={onClose}
                className="pressable h-9 px-4 rounded-[4px] text-[13px] font-medium disabled:opacity-40"
                style={{
                  background: "var(--surface)",
                  border: "1px solid var(--line-strong)",
                  color: "var(--ink-2)",
                }}
              >
                取消
              </button>
              <button
                type="button"
                onClick={handleParse}
                disabled={!isReady || status === "parsing"}
                className="pressable h-9 px-5 rounded-[4px] text-[13px] font-semibold disabled:opacity-40"
                style={{
                  background: "var(--accent)",
                  color: "var(--surface)",
                }}
              >
                {status === "parsing" ? "处理中…" : status === "review" ? "确认入库" : "预览入库信息"}
              </button>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
