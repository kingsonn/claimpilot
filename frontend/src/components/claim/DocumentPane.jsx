import { useEffect, useRef, useState } from "react";
import { ZoomIn, ZoomOut } from "lucide-react";
import { api, words } from "@/lib/api";
import { Button } from "@/components/ui/button";

const DOC = { bill: "Bill", discharge: "Discharge", prescription: "Prescription", id: "Member ID", lab: "Lab report", other: "Other" };

const useImage = (id) => {
  const [url, setUrl] = useState(null);
  useEffect(() => {
    if (!id) return;
    let made, off = false;
    setUrl(null);
    api.get(`/pages/${id}/image`, { responseType: "blob" }).then((r) => { if (!off) { made = URL.createObjectURL(r.data); setUrl(made); } }).catch(() => !off && setUrl("error"));
    return () => { off = true; if (made) URL.revokeObjectURL(made); };
  }, [id]);
  return url;
};

export const DocumentPane = ({ pages, focus, onPage }) => {
  const page = pages.find((p) => p.id === focus.pageId) || pages[0];
  const url = useImage(page?.id);
  const [zoom, setZoom] = useState(1);
  const [text, setText] = useState(false);
  const mark = useRef(null);
  useEffect(() => { mark.current?.scrollIntoView({ block: "center", behavior: "smooth" }); }, [focus, url]);
  if (!page) return <p className="p-8 text-sm text-muted-foreground">No pages yet.</p>;
  const [x0, y0, x1, y1] = focus.box || [];
  return (
    <div className="flex h-full flex-col" data-testid="document-pane">
      <div className="flex items-center gap-1 overflow-x-auto border-b p-2">
        {pages.map((p) => <button key={p.id} onClick={() => onPage(p.id)} data-testid={`page-tab-${p.index + 1}`} className={`shrink-0 rounded px-2.5 py-1.5 text-xs transition-colors ${p.id === page.id ? "bg-primary text-white" : "hover:bg-accent"}`}>{p.index + 1}. {DOC[p.data?.doc_type] || "Page"}</button>)}
      </div>
      <div className="flex items-center gap-1 border-b px-2 py-1 text-xs text-muted-foreground">
        <span className="mr-auto truncate">{page.file}{page.data?.language && page.data.language !== "english" && `, ${words(page.data.language)}`}{page.data?.handwritten && ", handwritten"}</span>
        <Button variant="ghost" size="sm" onClick={() => setText(!text)} data-testid="toggle-page-text">{text ? "Show page" : page.data?.english_translation ? "Text and English" : "Show text"}</Button>
        <Button variant="ghost" size="icon" aria-label="Zoom out" onClick={() => setZoom(Math.max(1, zoom - 0.5))} data-testid="zoom-out"><ZoomOut /></Button>
        <Button variant="ghost" size="icon" aria-label="Zoom in" onClick={() => setZoom(Math.min(3, zoom + 0.5))} data-testid="zoom-in"><ZoomIn /></Button>
      </div>
      <div className="min-h-0 flex-1 overflow-auto bg-[#d9dfeb] p-3">
        {text ? (
          <div className="grid gap-4 rounded bg-white p-5 text-sm leading-relaxed md:grid-cols-2" data-testid="page-text">
            <div className="whitespace-pre-wrap"><h3 className="mb-2 font-bold">As written</h3>{page.data?.full_text}</div>
            {page.data?.english_translation && <div className="whitespace-pre-wrap"><h3 className="mb-2 font-bold">In English</h3>{page.data.english_translation}</div>}
          </div>
        ) : url === "error" ? <p className="p-6 text-sm">This page could not be shown.</p> : url && (
          <div className="relative mx-auto" style={{ width: `${zoom * 100}%` }}>
            <img src={url} alt={`Page ${page.index + 1}`} className="w-full" data-testid="page-image" />
            {focus.box && focus.pageId === page.id && <span ref={mark} key={focus.box.join()} className="marker absolute rounded-sm" data-testid="source-highlight" style={{ left: `${x0 * 100 - 0.6}%`, top: `${y0 * 100 - 0.4}%`, width: `${(x1 - x0) * 100 + 1.2}%`, height: `${(y1 - y0) * 100 + 0.8}%` }} />}
          </div>
        )}
      </div>
    </div>
  );
};
