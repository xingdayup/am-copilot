import { useState } from "react";
import ChatPanel from "./ChatPanel";
import TracePanel from "./TracePanel";
import AddCaseModal from "./AddCaseModal";
import { sendChat, addCase } from "./api";

export default function App() {
  const [messages, setMessages] = useState([]);
  const [trace, setTrace] = useState(null);
  const [conversationId, setConversationId] = useState(null);
  const [showModal, setShowModal] = useState(false);

  async function handleSend(text) {
    setMessages((m) => [...m, { role: "user", text }]);
    const res = await sendChat(text, conversationId);
    setConversationId(res.conversation_id);
    setMessages((m) => [...m, { role: "assistant", text: res.answer }]);
    setTrace(res.trace);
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
      <div className="w-1/2 h-full"><ChatPanel messages={messages} onSend={handleSend} onAddCase={() => setShowModal(true)} /></div>
      <div className="w-1/2 h-full"><TracePanel trace={trace} /></div>
      {showModal && <AddCaseModal onClose={() => setShowModal(false)} onSubmit={handleAddCase} />}
    </div>
  );
}
