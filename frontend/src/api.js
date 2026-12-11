const API_BASE = import.meta.env.VITE_API_BASE || "http://localhost:8000/api";

export async function sendChat(message, conversationId) {
  const res = await fetch(`${API_BASE}/chat`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ message, conversation_id: conversationId }),
  });
  return res.json();
}

export async function addCase(rawText) {
  const res = await fetch(`${API_BASE}/add_case`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ raw_text: rawText }),
  });
  if (!res.ok) {
    throw new Error(`add_case failed: ${res.status}`);
  }
  return res.json();
}
