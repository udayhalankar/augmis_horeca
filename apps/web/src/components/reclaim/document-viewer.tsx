"use client";
/* Shows a RECLAIM document (PDF or image) inside a dialog instead of downloading it. The file is fetched with the signed-in
   session and shown from memory, so nothing is cached or left behind; Download saves the same copy. */
import {useEffect, useState} from "react";
import {Download} from "lucide-react";
import {RecordDialog} from "@/components/ui/record-dialog";
import {saveInApp} from "./android";

export type Viewable = {url: string; title: string; filename: string};

export function DocumentViewer({doc, onClose}: {doc: Viewable; onClose: () => void}) {
  const [file, setFile] = useState<{src: string; type: string} | null>(null); const [error, setError] = useState("");
  useEffect(() => {
    let src = ""; let live = true;
    void fetch(doc.url, {cache: "no-store"}).then(async r => {
      if (!r.ok) throw new Error(r.status === 404 ? "This document is no longer available." : "The document could not be opened.");
      const blob = await r.blob(); src = URL.createObjectURL(blob);
      if (live) setFile({src, type: blob.type}); else URL.revokeObjectURL(src);
    }).catch((e: unknown) => { if (live) setError(e instanceof Error ? e.message : "The document could not be opened."); });
    return () => { live = false; if (src) URL.revokeObjectURL(src); };
  }, [doc.url]);
  return <RecordDialog title={doc.title} onClose={onClose}>
    <div className="rcl-viewer">
      {error && <p role="alert" className="error-box">{error}</p>}
      {!file && !error && <p className="muted">Opening…</p>}
      {file && (file.type === "application/pdf"
        ? <object data={file.src} type="application/pdf" aria-label={doc.title}><p>This browser cannot show PDFs here. Use Download.</p></object>
        // eslint-disable-next-line @next/next/no-img-element -- an in-memory private file; the image optimiser cannot fetch it
        : <img src={file.src} alt={doc.title}/>)}
      {file && <div className="rcl-viewer-actions"><a className="button-secondary" href={file.src} download={doc.filename} onClick={e => { const app = (window as unknown as {ReclaimAndroid?: unknown}).ReclaimAndroid;
        if (app) { e.preventDefault(); void fetch(file.src).then(r => r.blob()).then(b => saveInApp(b, doc.filename)); } }}><Download aria-hidden="true"/>Download</a></div>}
    </div>
  </RecordDialog>;
}
