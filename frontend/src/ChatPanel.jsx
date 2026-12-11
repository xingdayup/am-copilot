export default function ChatPanel({ messages, onSend, onAddCase, streaming }) {
  return (
    <div className="flex flex-col h-full">
      <div className="flex items-center justify-between p-4 border-b bg-white">
        <h1 className="font-bold text-lg">AM Copilot</h1>
        <button onClick={onAddCase} className="text-sm bg-blue-600 text-white px-3 py-1 rounded">新增案例</button>
      </div>
      <div className="flex-1 overflow-auto p-4 space-y-4 bg-gray-50">
        {messages.map((m, i) => (
          <div key={m.id || i} className={`max-w-3xl p-4 rounded-lg ${m.role === "user" ? "bg-blue-50 ml-auto" : "bg-white shadow-sm border"}`}>
            <div className="text-sm whitespace-pre-wrap">
              {m.text}
              {m.role === "assistant" && m.status && (
                <span className="text-gray-400 animate-pulse">{m.text ? " ▍" : `${m.status}…`}</span>
              )}
            </div>
          </div>
        ))}
      </div>
      <form className="p-4 bg-white border-t" onSubmit={(e) => { e.preventDefault(); const t = e.target.text.value; if (t && !streaming) { onSend(t); e.target.reset(); } }}>
        <div className="flex gap-2">
          <input name="text" className="flex-1 border rounded-lg p-2" placeholder="输入业务问题..." disabled={streaming} />
          <button type="submit" disabled={streaming} className="bg-blue-600 text-white px-4 py-2 rounded-lg disabled:opacity-50">
            {streaming ? "回答中…" : "发送"}
          </button>
        </div>
      </form>
    </div>
  );
}
