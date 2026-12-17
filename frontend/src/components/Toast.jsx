import { CheckCircle2, AlertCircle, Info } from "lucide-react";

export default function Toast({ toast }) {
  if (!toast) return null;

  const toneStyle =
    toast.type === "error"
      ? {
          bg: "var(--danger-soft)",
          border: "var(--danger)",
          color: "var(--danger)",
          Icon: AlertCircle,
        }
      : toast.type === "info"
        ? {
            bg: "var(--surface-raised)",
            border: "var(--line-strong)",
            color: "var(--ink)",
            Icon: Info,
          }
        : {
            bg: "var(--surface-raised)",
            border: "var(--emerald-line)",
            color: "var(--emerald)",
            Icon: CheckCircle2,
          };

  const Icon = toneStyle.Icon;

  return (
    <div
      role="status"
      aria-live="polite"
      className="fixed bottom-6 left-1/2 -translate-x-1/2 z-[70] pointer-events-none animate-fade-up"
    >
      <div
        className="flex items-center gap-2.5 px-4 py-2.5 rounded-full text-[13px] font-medium"
        style={{
          background: toneStyle.bg,
          border: `1px solid ${toneStyle.border}`,
          color: "var(--ink)",
          boxShadow: "var(--shadow-md)",
        }}
      >
        <Icon size={15} style={{ color: toneStyle.color }} className="shrink-0" />
        <span>{toast.message}</span>
      </div>
    </div>
  );
}
