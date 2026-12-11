import { useState } from "react";

export default function AddCaseModal({ onClose, onSubmit }) {
  const [text, setText] = useState("");
  return (
    <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-50">
      <div className="bg-white p-6 rounded-lg w-96">
        <h3 className="font-bold mb-2">新增案例</h3>
        <textarea className="w-full border rounded p-2 h-40" value={text} onChange={(e) => setText(e.target.value)} />
        <div className="mt-4 flex justify-end gap-2">
          <button onClick={onClose} className="px-3 py-1 border rounded">取消</button>
          <button onClick={() => onSubmit(text)} className="px-3 py-1 bg-blue-600 text-white rounded">解析</button>
        </div>
      </div>
    </div>
  );
}
