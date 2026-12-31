const API_BASE = import.meta.env.VITE_API_BASE || "/api";

export const AUTH_REQUIRED = "am:auth-required";
let requests = new AbortController();

export function abortBusinessRequests() {
  requests.abort();
  requests = new AbortController();
}

async function businessRequest(url, options) {
  const { signal } = requests;
  const res = await fetch(url, { ...options, signal });
  if (!signal.aborted && (res.status === 401 || res.status === 503)) {
    window.dispatchEvent(new Event(AUTH_REQUIRED));
  }
  return res;
}

export async function authRequest(action, credentials) {
  const options = action === "status" ? {} : {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(credentials || {}),
  };
  const res = await fetch(API_BASE + "/auth/" + action, { ...options, cache: "no-store" });
  const data = await res.json();
  if (!res.ok) throw new Error(data.detail || "登录服务暂时不可用");
  return data;
}

async function parseJsonOrThrow(res, fallbackPrefix) {
  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      const err = await res.json();
      if (err?.detail) detail = err.detail;
    } catch {
      // ignore
    }
    throw new Error(`${fallbackPrefix}：${detail}`);
  }
  return res.json();
}

export async function fetchStats() {
  const res = await businessRequest(`${API_BASE}/stats`);
  return parseJsonOrThrow(res, "获取统计失败");
}

export async function fetchTopics() {
  return parseJsonOrThrow(await businessRequest(`${API_BASE}/topics`), "主题加载失败");
}

export async function fetchCases(params = {}) {
  const sp = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (v !== undefined && v !== null && v !== "" && v !== false) {
      sp.set(k, String(v));
    }
  });
  const res = await businessRequest(`${API_BASE}/cases?${sp.toString()}`);
  return parseJsonOrThrow(res, "获取案例列表失败");
}

export async function fetchCaseDetail(caseId) {
  const res = await businessRequest(`${API_BASE}/cases/${encodeURIComponent(caseId)}`);
  return parseJsonOrThrow(res, "读取案例原档失败");
}

export async function fetchMaterialAssetsSummary() {
  const res = await businessRequest(`${API_BASE}/materials/assets_summary`);
  return parseJsonOrThrow(res, "获取多模态物料统计失败");
}

export async function fetchMaterialDocs(params = {}) {
  const sp = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (v !== undefined && v !== null && v !== "") {
      sp.set(k, String(v));
    }
  });
  const res = await businessRequest(`${API_BASE}/materials/docs?${sp.toString()}`);
  return parseJsonOrThrow(res, "检索官方物料文档失败");
}

export async function fetchMaterialDocDetail(filename) {
  const res = await businessRequest(`${API_BASE}/materials/doc_detail/${encodeURIComponent(filename)}`);
  return parseJsonOrThrow(res, "读取官方文档全文失败");
}

export async function fetchMaterialPosters(params = {}) {
  const sp = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (v !== undefined && v !== null && v !== "" && v !== false) {
      sp.set(k, String(v));
    }
  });
  const res = await businessRequest(`${API_BASE}/materials/posters?${sp.toString()}`);
  return parseJsonOrThrow(res, "检索海报长图失败");
}

export async function searchPostersByImage(file, hint = "") {
  const form = new FormData();
  form.append("file", file);
  if (hint) form.append("hint", hint);
  const res = await businessRequest(`${API_BASE}/materials/search_by_image`, {
    method: "POST",
    body: form,
  });
  return parseJsonOrThrow(res, "以图搜海报失败");
}

export async function sendChat(message, conversationId) {
  const res = await businessRequest(`${API_BASE}/chat`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ message, conversation_id: conversationId }),
  });
  return parseJsonOrThrow(res, "请求失败");
}

export async function sendChatStream(message, conversationId, handlers) {
  const res = await businessRequest(`${API_BASE}/chat/stream`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ message, conversation_id: conversationId }),
  });
  if (!res.ok || !res.body) {
    let detail = `HTTP ${res.status}`;
    try {
      const errJson = await res.json();
      if (errJson?.detail) detail = errJson.detail;
    } catch {
      // ignore
    }
    throw new Error(`流式检索失败：${detail}`);
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder("utf-8");
  let buf = "";

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buf += decoder.decode(value, { stream: true });

    let sep;
    while ((sep = buf.indexOf("\n\n")) >= 0) {
      const frame = buf.slice(0, sep);
      buf = buf.slice(sep + 2);

      let event = "message";
      const dataLines = [];
      for (const line of frame.split("\n")) {
        if (line.startsWith("event:")) event = line.slice(6).trim();
        else if (line.startsWith("data:")) dataLines.push(line.slice(5).trim());
      }
      if (!dataLines.length) continue;
      let payload = null;
      try {
        payload = JSON.parse(dataLines.join("\n"));
      } catch {
        continue;
      }
      const handler = handlers?.[event];
      if (handler) handler(payload);
    }
  }
}

export async function parseCaseFile(file) {
  const form = new FormData();
  form.append("file", file);
  const res = await businessRequest(`${API_BASE}/parse_case_file`, {
    method: "POST",
    body: form,
  });
  return parseJsonOrThrow(res, "多模态文件解析失败");
}

export async function previewCase(rawText) {
  const res = await businessRequest(API_BASE + "/preview_case", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ raw_text: rawText }),
  });
  return parseJsonOrThrow(res, "无法预览");
}

export async function addCase(rawText, mediaToken = null) {
  const res = await businessRequest(`${API_BASE}/add_case`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ raw_text: rawText, media_token: mediaToken || null }),
  });
  return parseJsonOrThrow(res, "入库失败");
}

export async function fetchWikiPages(params = {}) {
  const sp = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (v !== undefined && v !== null && v !== "") sp.set(k, String(v));
  });
  const qs = sp.toString();
  const res = await businessRequest(`${API_BASE}/wiki${qs ? `?${qs}` : ""}`);
  return parseJsonOrThrow(res, "加载方法论百科失败");
}

export async function fetchWikiPage(pageId) {
  const res = await businessRequest(`${API_BASE}/wiki/${encodeURIComponent(pageId)}`);
  return parseJsonOrThrow(res, "读取百科页面失败");
}

export async function lintWiki() {
  const res = await businessRequest(`${API_BASE}/wiki/lint`, { method: "POST" });
  return parseJsonOrThrow(res, "百科核验失败");
}

export async function compileWiki(options = {}) {
  const res = await businessRequest(`${API_BASE}/wiki/compile`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      page_id: options.pageId || null,
      force: Boolean(options.force),
      use_llm: options.useLlm !== false,
    }),
  });
  return parseJsonOrThrow(res, "百科编译失败");
}
