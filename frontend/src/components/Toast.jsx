import { CheckCircle2, AlertCircle, Info } from "lucide-react";

export default function Toast({ toast }) {
  if (!toast) return null;

  const isError = toast.type === "error";
  const Icon = isError ? AlertCircle : toast.type === "info" ? Info : CheckCircle2;

  return (
    <div
      role="status"
      aria-live="polite"
      className="fixed bottom-6 left-1/2 -translate-x-1/2 z-[70] pointer-events-none animate-fade-up"
    >
      <div
        className="flex items-center gap-2.5 px-4 py-2.5 rounded-full text-[13px] font-medium"
        style={{
          background: isError ? "var(--danger)" : "var(--accent-hover)",
          color: "#ffffff",
          boxShadow: "var(--shadow-md)",
        }}
      >
        <Icon size={15} className="shrink-0" />
        <span>{toast.message}</span>
      </div>
    </div>
  );
}
