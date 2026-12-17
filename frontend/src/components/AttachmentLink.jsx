import { ExternalLink, Paperclip } from "lucide-react";

export default function AttachmentLink({ file }) {
  const href = /^https?:\/\//i.test(file.link || "") ? file.link : "";
  const label = file.name || file.type || "未命名附件";
  if (!href) {
    return <span className="flex items-center gap-1.5 text-[12px]"><Paperclip size={12} />{label}（未收录链接）</span>;
  }
  return (
    <a className="flex items-center gap-1.5 text-[12px] hover:underline" style={{ color: "var(--accent)" }}
       href={href} target="_blank" rel="noopener noreferrer" title={label}>
      <ExternalLink size={12} className="shrink-0" />
      <span className="truncate">{label}</span>
    </a>
  );
}
