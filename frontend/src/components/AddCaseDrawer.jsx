import { useEffect, useState } from "react";
import { AlertCircle, CheckCircle2, ChevronLeft, FilePlus2, Search, Sparkles, Upload, Wand2 } from "lucide-react";
import { parseCaseFile, previewCase } from "../api";
import { SAMPLE_CASE_TEXT } from "../data/presets";
import CaseMediaGallery from "./CaseMediaGallery";

const MIN_CHARS = 50;
const MAX_FILE_SIZE = 15 * 1024 * 1024;
const MULTIMODAL_EXTS = new Set(["pptx", "png", "jpg", "jpeg", "webp"]);
const scriptCache = new Map();

function loadScript(src, ready) {
  if (!scriptCache.has(src)) {
    scriptCache.set(
      src,
      new Promise((resolve, reject) => {
        if (ready()) return resolve();
        const script = document.createElement("script");
        script.src = src;
        script.onload = () => (ready() ? resolve() : reject(new Error("解析组件加载失败")));
        script.onerror = () => reject(new Error("解析组件加载失败"));
        document.head.appendChild(script);
      })
    );
  }
  return scriptCache.get(src);
}

async function extractFileText(file) {
  const ext = (file.name.match(/\.([a-z0-9]+)$/i) || [])[1]?.toLowerCase() || "";
  if (!["txt", "md", "pdf", "doc", "docx", "pptx", "png", "jpg", "jpeg", "webp"].includes(ext)) {
    throw new Error("请选择 PPTX / 图片海报 / PDF / Word / TXT / MD 文件");
  }
  if (file.size > MAX_FILE_SIZE) throw new Error("文件不能超过 15 MB");

  if (MULTIMODAL_EXTS.has(ext)) {
    return parseCaseFile(file);
  }

  let value = "";
  if (ext === "txt" || ext === "md") {
    value = await file.text();
  } else if (ext === "pdf") {
    await loadScript("/pdf.min.js", () => Boolean(window.pdfjsLib));
    window.pdfjsLib.GlobalWorkerOptions.workerSrc = "/pdf.worker.min.js";
    const pdf = await window.pdfjsLib.getDocument({ data: await file.arrayBuffer() }).promise;
    const pages = [];
    for (let n = 1; n <= pdf.numPages; n++) {
      const page = await pdf.getPage(n);
      const content = await page.getTextContent();
      pages.push(content.items.map((item) => item.str || "").join(""));
    }
    value = pages.join("\n");
  } else if (ext === "docx") {
    await loadScript("/mammoth.browser.min.js", () => Boolean(window.mammoth));
    const result = await window.mammoth.extractRawText({ arrayBuffer: await file.arrayBuffer() });
    value = result.value || "";
  } else {
    // 老式 .doc 无可靠纯前端解析器，按文本尝试读取
    value = await file.text();
  }
  if (!value.trim()) throw new Error("未提取到文字内容，扫描件请改用图片上传或粘贴原文");
  return { raw_text: value, media_token: null, images: [], stats: null };
}

export default function AddCaseDrawer({ open, onClose, onSubmit, onSearchNewCase }) {
  const [text, setText] = useState("");
  const [status, setStatus] = useState("idle"); // idle | parsing | review | done | error
  const [errorMsg, setErrorMsg] = useState("");
  const [result, setResult] = useState(null);
  const [profile, setProfile] = useState(null);
  const [fileName, setFileName] = useState("");
  const [fileBusy, setFileBusy] = useState(false);
  const [dragging, setDragging] = useState(false);
  const [mediaToken, setMediaToken] = useState(null);
  const [stagedImages, setStagedImages] = useState([]);
  const [mediaStats, setMediaStats] = useState(null);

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
      const res = await onSubmit(text, mediaToken);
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
    setFileName("");
    setMediaToken(null);
    setStagedImages([]);
    setMediaStats(null);
  }

  async function handleFile(file) {
    if (!file) return;
    setErrorMsg("");
    setFileBusy(true);
    try {
      const parsed = await extractFileText(file);
      setText(parsed.raw_text || "");
      setMediaToken(parsed.media_token || null);
      setStagedImages(parsed.images || []);
      setMediaStats(parsed.stats || null);
      setFileName(file.name);
      setStatus("idle");
    } catch (e) {
      setFileName("");
      setMediaToken(null);
      setStagedImages([]);
      setMediaStats(null);
      setErrorMsg(`解析失败：${e?.message || "请尝试粘贴原文。"}`);
      setStatus("error");
    } finally {
      setFileBusy(false);
    }
  }

  return (
    <div className="h-full w-full flex flex-col animate-fade-in" style={{ background: "var(--bg)" }}>
      <div
        role="region"
        aria-label="录入新案例"
        className="w-full h-full flex flex-col"
        style={{ background: "var(--bg)" }}
      >
        <div className="h-16 shrink-0 px-5 sm:px-8 flex items-center justify-between">
          <div className="max-w-[1120px] mx-auto w-full flex items-center justify-between">
            <div className="flex items-center gap-2.5">
              <FilePlus2 size={18} style={{ color: "var(--accent)" }} />
              <h2
                className="font-serif-display text-[24px] font-bold tracking-tight"
                style={{ color: "var(--ink)" }}
              >
                新增案例
              </h2>
            </div>

            <button
              type="button"
              disabled={status === "parsing"}
              onClick={onClose}
              className="inline-flex items-center gap-1.5 text-[13.5px] font-semibold px-3 py-1.5 rounded-full pressable"
              style={{ border: "1px solid var(--line-strong)", color: "var(--accent)" }}
            >
              <ChevronLeft size={15} />
              <span>返回</span>
            </button>
          </div>
        </div>

        <div className="flex-1 min-h-0 overflow-y-auto px-5 sm:px-8 py-6">
          <div className="max-w-[1120px] mx-auto space-y-5">
          {status !== "done" ? (
            <>
              <div className="space-y-2">
                <div className="text-[16px] font-semibold" style={{ color: "var(--ink)" }}>
                  上传文件
                </div>
                <div
                  onDragOver={(e) => {
                    e.preventDefault();
                    setDragging(true);
                  }}
                  onDragLeave={() => setDragging(false)}
                  onDrop={(e) => {
                    e.preventDefault();
                    setDragging(false);
                    handleFile(e.dataTransfer.files?.[0]);
                  }}
                  className="rounded-2xl px-6 py-5 text-center transition-colors"
                  style={{
                    border: `1.5px dashed ${dragging ? "var(--accent)" : "var(--line-strong)"}`,
                    background: dragging ? "var(--accent-soft)" : "var(--surface)",
                  }}
                >
                  <label
                    className={`inline-flex flex-col items-center gap-1.5 ${fileBusy || status === "parsing" ? "opacity-60" : "cursor-pointer"}`}
                  >
                    <input
                      type="file"
                      accept=".pptx,.png,.jpg,.jpeg,.webp,.txt,.md,.pdf,.doc,.docx,image/png,image/jpeg,image/webp,application/pdf,application/vnd.openxmlformats-officedocument.presentationml.presentation"
                      className="hidden"
                      disabled={fileBusy || status === "parsing"}
                      onChange={(e) => {
                        handleFile(e.target.files?.[0]);
                        e.target.value = "";
                      }}
                    />
                    <Upload size={22} style={{ color: "var(--accent)" }} />
                    <span className="text-[14px] font-medium" style={{ color: "var(--ink)" }}>
                      {fileBusy
                        ? "正在多模态解析文件（文字 / 表格 / 配图）…"
                        : fileName
                          ? `已读取：${fileName}（可在下方修改原文）`
                          : "点击选择文件或拖拽到此处"}
                    </span>
                    <small className="text-[12.5px]" style={{ color: "var(--ink-3)" }}>
                      支持 PPTX 课件 / 图片海报（PNG/JPG/WEBP）/ PDF / Word / TXT / MD，不超过 15 MB
                    </small>
                  </label>
                </div>

                {mediaStats && (
                  <div
                    className="rounded-2xl p-4 space-y-3"
                    style={{
                      background: "var(--surface)",
                      border: "1px solid var(--line-strong)",
                    }}
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2 text-[13px]">
                      <div className="flex items-center gap-2 font-semibold" style={{ color: "var(--ink)" }}>
                        <Sparkles size={14} style={{ color: "var(--accent)" }} />
                        <span>
                          多模态解析完成：
                          {mediaStats.slide_count} 页
                          {mediaStats.table_count > 0 ? ` · ${mediaStats.table_count} 张表格` : ""}
                          {mediaStats.image_count > 0 ? ` · ${mediaStats.image_count} 张配图` : ""}
                        </span>
                      </div>
                      <span
                        className="text-[11.5px] px-2.5 py-0.5 rounded-full font-medium"
                        style={{
                          background: mediaStats.vlm_parsed_count > 0 ? "var(--accent-soft)" : "var(--bg-band)",
                          color: mediaStats.vlm_parsed_count > 0 ? "var(--accent-hover)" : "var(--ink-2)",
                        }}
                      >
                        {mediaStats.vlm_parsed_count > 0
                          ? `VLM 已解析 ${mediaStats.vlm_parsed_count} 张图`
                          : "本地结构解析 · 已保留原图"}
                      </span>
                    </div>
                    <CaseMediaGallery items={stagedImages} />
                  </div>
                )}
              </div>

              <div>
                <div className="flex items-center justify-between mb-2">
                  <label
                    htmlFor="case-raw-input"
                    className="text-[16px] font-semibold"
                    style={{ color: "var(--ink)" }}
                  >
                    或粘贴原文
                  </label>
                  <button
                    type="button"
                    disabled={status === "parsing"}
                    onClick={() => {
                      setText(SAMPLE_CASE_TEXT);
                      setFileName("");
                      setErrorMsg("");
                      setStatus("idle");
                    }}
                    className="pressable inline-flex items-center gap-1.5 text-[13.5px] font-medium px-3 py-1 rounded-full disabled:opacity-40"
                    style={{
                      background: "var(--accent-soft)",
                      color: "var(--accent-hover)",
                      border: "1px solid var(--accent-line)",
                    }}
                  >
                    <Wand2 size={13} />
                    <span>填入示例复盘稿</span>
                  </button>
                </div>

                <textarea
                  id="case-raw-input"
                  value={text}
                  onChange={(e) => {
                    setText(e.target.value);
                    setFileName("");
                    setErrorMsg("");
                    setStatus("idle");
                  }}
                  disabled={status === "parsing"}
                  placeholder="建议首行写标题，包含领导人姓名、核心业务痛点与具体赋能动作（≥ 50 字）…"
                  className="w-full h-64 rounded-2xl p-4 text-[14px] leading-relaxed resize-none outline-none transition-shadow"
                  style={{
                    background: "var(--bg)",
                    border: "1px solid var(--line-strong)",
                    color: "var(--ink)",
                  }}
                />
              </div>

              {status === "review" && profile && (
                <section
                  className="rounded-2xl p-4 space-y-2 text-[13.5px]"
                  style={{
                    background: "var(--accent-soft)",
                    border: "1px solid var(--accent-line)",
                  }}
                >
                  <h3 className="font-bold" style={{ color: "var(--accent-hover)" }}>
                    确认入库信息
                  </h3>
                  <p className="font-semibold" style={{ color: "var(--ink)" }}>
                    {profile.title || "未识别标题"}
                  </p>
                  <p style={{ color: "var(--ink-2)" }}>
                    {[
                      profile.leader || "未署名",
                      profile.city || "属地未注明",
                      profile.city_tier || "城市级别未注明",
                      profile.rank_current || "职级未注明",
                    ].join(" · ")}
                  </p>
                  <p className="text-[12px] leading-5" style={{ color: "var(--ink-3)" }}>
                    请核对原文和授权范围。修改原文后需重新预览。建议在前 200 字单独列出姓名、属地、城市级别和 PF 年度职级。
                  </p>
                </section>
              )}

              {status === "parsing" && (
                <p role="status" className="flex items-center gap-2 text-[13.5px]" style={{ color: "var(--accent)" }}>
                  <span className="am-spinner" aria-hidden="true">
                    <i />
                    <i />
                    <i />
                  </span>
                  <span>正在处理，请等待结果…</span>
                </p>
              )}

              {status === "error" && (
                <div
                  className="rounded-xl p-3.5 text-[13px] flex items-start gap-2.5"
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
              className="rounded-2xl p-5 space-y-4 animate-fade-up"
              style={{
                background: "var(--accent-soft)",
                border: "1px solid var(--accent-line)",
              }}
            >
              <div className="flex items-center gap-2.5">
                <CheckCircle2 size={20} style={{ color: "var(--ok)" }} />
                <div>
                  <div className="text-[15px] font-bold" style={{ color: "var(--ink)" }}>
                    案例已完成入库与索引更新
                  </div>
                  <div className="text-[12.5px]" style={{ color: "var(--ink-2)" }}>
                    现已可在赋能工作台与案例库中即时检索
                  </div>
                </div>
              </div>

              <div
                className="rounded-xl p-4 space-y-2 text-[13px]"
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
                {(result?.media_count ?? 0) > 0 && (
                  <div className="flex justify-between">
                    <span style={{ color: "var(--ink-3)" }}>已关联配图/海报</span>
                    <span className="font-mono font-semibold" style={{ color: "var(--accent)" }}>
                      {result.media_count} 张
                    </span>
                  </div>
                )}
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
                className="am-btn-primary w-full"
              >
                <Search size={14.5} />
                <span>立即在赋能工作台检索此案例</span>
              </button>
            </div>
          )}
          </div>
        </div>

        <div
          className="shrink-0 px-5 sm:px-8 py-4"
          style={{
            borderTop: "1px solid var(--line)",
            background: "var(--bg)",
          }}
        >
          <div className="max-w-[1120px] mx-auto flex items-center justify-between gap-3">
          {status === "done" ? (
            <>
              <button type="button" onClick={handleReset} className="am-btn-ghost">
                继续录入下一篇
              </button>
              <button
                type="button"
                onClick={() => {
                  handleReset();
                  onClose();
                }}
                className="am-btn-primary"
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
                className="am-btn-ghost"
              >
                取消
              </button>
              <button
                type="button"
                onClick={handleParse}
                disabled={!isReady || status === "parsing"}
                className="am-btn-primary"
              >
                {status === "parsing" ? "处理中…" : status === "review" ? "确认入库" : "预览入库信息"}
              </button>
            </>
          )}
          </div>
        </div>
      </div>
    </div>
  );
}
