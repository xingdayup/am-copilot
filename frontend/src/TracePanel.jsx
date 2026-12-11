export default function TracePanel({ trace }) {
  return (
    <div className="h-full overflow-auto p-4 bg-gray-50 text-sm border-l">
      <h3 className="font-bold mb-2 text-gray-700">检索轨迹</h3>
      {trace?.steps?.map((s, i) => (
        <div key={i} className="mb-3">
          <div className="font-semibold text-blue-700">{s.step}</div>
          <pre className="whitespace-pre-wrap text-xs text-gray-600 bg-white p-2 rounded border">{JSON.stringify(s.detail, null, 2)}</pre>
        </div>
      ))}
    </div>
  );
}
