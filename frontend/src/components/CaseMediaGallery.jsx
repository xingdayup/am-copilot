import { useState } from "react";
import { Image as ImageIcon, X } from "lucide-react";

export default function CaseMediaGallery({ items = [], compact = false }) {
  const [zoom, setZoom] = useState(null);

  if (!items || !items.length) return null;

  return (
    <div className="space-y-2.5">
      <div className="flex items-center gap-1.5 text-[12.5px] font-bold" style={{ color: "var(--ink)" }}>
        <ImageIcon size={13.5} style={{ color: "var(--accent)" }} />
        <span>PPT 配图与海报原图 ({items.length})</span>
      </div>

      <div className={`grid gap-2.5 ${compact ? "grid-cols-2" : "grid-cols-2 sm:grid-cols-3 md:grid-cols-4"}`}>
        {items.map((item, idx) => {
          const src = item.url || item.preview_url;
          const label = item.source_kind === "poster_image" ? "海报原图" : `第 ${item.page_no || idx + 1} 页`;
          return (
            <button
              key={item.filename || idx}
              type="button"
              onClick={() => setZoom({ ...item, src, label })}
              className="group text-left rounded-xl overflow-hidden transition-all"
              style={{
                background: "var(--surface)",
                border: "1px solid var(--line)",
              }}
              title="点击放大查看原图"
            >
              <div
                className="relative w-full overflow-hidden flex items-center justify-center"
                style={{ aspectRatio: "16 / 10", background: "var(--bg-band)" }}
              >
                <img
                  src={src}
                  alt={item.caption || label}
                  loading="lazy"
                  className="w-full h-full object-cover group-hover:scale-[1.03] transition-transform duration-200"
                />
                <span
                  className="absolute top-1.5 left-1.5 text-[10.5px] font-semibold px-2 py-0.5 rounded-full"
                  style={{
                    background: "rgba(21, 34, 52, 0.72)",
                    color: "#ffffff",
                  }}
                >
                  {label}
                </span>
              </div>
              {item.caption && (
                <div
                  className="px-2.5 py-2 text-[11.5px] leading-snug line-clamp-2"
                  style={{ color: "var(--ink-2)" }}
                >
                  {item.caption}
                </div>
              )}
            </button>
          );
        })}
      </div>

      {zoom && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="原图预览"
          onClick={() => setZoom(null)}
          className="fixed inset-0 z-50 flex items-center justify-center p-5 animate-fade-in"
          style={{ background: "rgba(15, 23, 38, 0.78)", backdropFilter: "blur(3px)" }}
        >
          <div
            onClick={(e) => e.stopPropagation()}
            className="max-w-4xl w-full rounded-2xl overflow-hidden shadow-2xl"
            style={{ background: "var(--surface)", border: "1px solid var(--line-strong)" }}
          >
            <div
              className="px-4 py-3 flex items-center justify-between gap-3"
              style={{ borderBottom: "1px solid var(--line)" }}
            >
              <div className="min-w-0">
                <div className="text-[13.5px] font-bold truncate" style={{ color: "var(--ink)" }}>
                  {zoom.label} · {zoom.filename}
                </div>
                {zoom.width > 0 && (
                  <div className="text-[11.5px] font-mono" style={{ color: "var(--ink-3)" }}>
                    {zoom.width} × {zoom.height}
                  </div>
                )}
              </div>
              <button
                type="button"
                onClick={() => setZoom(null)}
                aria-label="关闭大图预览"
                className="w-8 h-8 rounded-full grid place-items-center"
                style={{ background: "var(--bg-band)", color: "var(--ink-2)" }}
              >
                <X size={16} />
              </button>
            </div>
            <div
              className="p-4 flex items-center justify-center max-h-[70vh] overflow-auto"
              style={{ background: "var(--bg)" }}
            >
              <img
                src={zoom.src}
                alt={zoom.caption || zoom.filename}
                className="max-w-full max-h-[64vh] object-contain rounded-lg"
              />
            </div>
            {zoom.caption && (
              <div
                className="px-4 py-3 text-[13px] leading-relaxed"
                style={{ borderTop: "1px solid var(--line)", color: "var(--ink-2)" }}
              >
                {zoom.caption}
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
