import { useState } from "react";

export default function AddCaseModal({ onClose, onSubmit }) {
  const [text, setText] = useState("");
  const [status, setStatus] = useState("idle"); // idle | parsing | done | error
  const [result, setResult] = useState(null);

  async function handleParse() {
    if (!text.trim()) return;
    setStatus("parsing");
    try {
      const res = await onSubmit(text);
      setResult(res?.parsed || null);
      setStatus("done");
    } catch (e) {
      setStatus("error");
    }
  }

  return (
    <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-50">
      <div className="bg-white p-6 rounded-lg w-[560px] max-h-[85vh] overflow-auto">
        <h3 className="font-bold mb-2">新增案例</h3>
        <p className="text-xs text-gray-500 mb-2">
          粘贴访谈稿或复盘文字，系统会解析字段、抽取经验并增量入库，完成后即可在问答中检索到。
        </p>
        <textarea
          className="w-full border rounded p-2 h-48 text-sm"
          placeholder="在此粘贴案例原文…"
          value={text}
          onChange={(e) => setText(e.target.value)}
          disabled={status === "parsing"}
        />
        {status === "done" && result && (
          <div className="mt-3 text-sm bg-green-50 border border-green-200 rounded p-3">
            <div className="font-semibold text-green-700 mb-1">已入库</div>
            <div>案例编号：{result.case_id}</div>
            <div>标题：{result.title || "(未识别)"}</div>
            <div>领导人：{result.leader || "(未识别)"}</div>
            <div>抽取经验：{result.experiences} 条</div>
          </div>
        )}
        {status === "error" && (
          <div className="mt-3 text-sm text-red-600">解析失败，请检查内容后重试。</div>
        )}
        <div className="mt-4 flex justify-end gap-2">
          <button onClick={onClose} className="px-3 py-1 border rounded">
            {status === "done" ? "关闭" : "取消"}
          </button>
          {status !== "done" && (
            <button
              onClick={handleParse}
              disabled={status === "parsing"}
              className="px-3 py-1 bg-blue-600 text-white rounded disabled:opacity-50"
            >
              {status === "parsing" ? "解析中…" : "解析并入库"}
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
