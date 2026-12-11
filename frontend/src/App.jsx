import { useState, useRef } from "react";
import ChatPanel from "./ChatPanel";
import TracePanel from "./TracePanel";
import AddCaseModal from "./AddCaseModal";
import { sendChatStream, addCase } from "./api";

export default function App() {
  const [messages, setMessages] = useState([]);
  const [trace, setTrace] = useState(null);
  const [conversationId, setConversationId] = useState(null);
  const [showModal, setShowModal] = useState(false);
  const [streaming, setStreaming] = useState(false);
  const idRef = useRef(0);

  async function handleSend(text) {
    setMessages((m) => [...m, { role: "user", text }]);
    setTrace({ steps: [] });
    setStreaming(true);

    const assistantId = ++idRef.current;
    setMessages((m) => [...m, { id: assistantId, role: "assistant", text: "", status: "正在诊断" }]);

    const updateAssistant = (patch) => {
      setMessages((m) =>
        m.map((msg) => (msg.role === "assistant" && msg.id === assistantId ? { ...msg, ...patch } : msg))
      );
    };

    try {
      await sendChatStream(text, conversationId, {
        step: (payload) => {
          setTrace((t) => ({ ...(t || {}), steps: [...((t || {}).steps || []), payload] }));
          const status = payload.step === "diagnose" ? "正在检索" : payload.step === "retrieve" ? "正在生成" : undefined;
          if (status) updateAssistant({ status });
        },
        token: (payload) => {
          setMessages((m) =>
            m.map((msg) =>
              msg.role === "assistant" && msg.id === assistantId
                ? { ...msg, text: msg.text + payload.text }
                : msg
            )
          );
        },
        done: (payload) => {
          if (payload.conversation_id) setConversationId(payload.conversation_id);
          setTrace((t) => ({ ...(t || {}), ...(payload.trace || {}) }));
          updateAssistant({ status: undefined });
        },
        error: (payload) => {
          updateAssistant({ text: `请求失败：${payload.message || "未知错误"}`, status: undefined });
        },
      });
    } catch (e) {
      updateAssistant({ text: `请求失败：${e.message}`, status: undefined });
    } finally {
      setStreaming(false);
    }
  }

  async function handleAddCase(raw) {
    const res = await addCase(raw);
    if (!res || !res.case_id) {
      throw new Error("add_case failed");
    }
    return res;
  }

  return (
    <div className="flex h-screen bg-gray-100">
      <div className="w-1/2 h-full">
        <ChatPanel messages={messages} onSend={handleSend} onAddCase={() => setShowModal(true)} streaming={streaming} />
      </div>
      <div className="w-1/2 h-full">
        <TracePanel trace={trace} />
      </div>
      {showModal && <AddCaseModal onClose={() => setShowModal(false)} onSubmit={handleAddCase} />}
    </div>
  );
}
