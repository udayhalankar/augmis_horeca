"use client";
/* Files chosen while filling a procurement form. They are uploaded to the shared Documents register
   (linked to the saved requirement or supplier invoice) right after the record is saved. */
import {FileText, Paperclip, Trash2, Upload} from "lucide-react";
import {api} from "@/lib/api";

export type PendingFile = {file: File; title: string};
type Catalog = {categories: {id: string; code: string; name: string; is_active: boolean}[]; can_write: boolean; max_bytes: number};

let cached: Promise<Catalog> | null = null;
export const documentsCatalog = () => (cached ||= api.request<Catalog>("/documents/catalog").catch(e => { cached = null; throw e; }));

const ACCEPT = ".pdf,.png,.jpg,.jpeg,.webp,.txt,.csv,.xlsx,.docx";

export function AttachmentPicker({files, onChange, disabled, hint}: {files: PendingFile[]; onChange: (f: PendingFile[]) => void; disabled?: boolean; hint: string}) {
  function add(list: FileList | null) {
    if (!list) return;
    onChange([...files, ...Array.from(list).filter(f => !files.some(x => x.file.name === f.name && x.file.size === f.size)).map(file => ({file, title: file.name.replace(/\.[^.]+$/, "").replace(/[_-]+/g, " ").slice(0, 200)}))]);
  }
  return <section className="pap">
    <h3><Paperclip aria-hidden="true"/>Supporting documents</h3>
    <p className="pap-hint">{hint}</p>
    {files.length > 0 && <ul className="pap-list">{files.map((f, i) => <li key={`${f.file.name}:${i}`}><FileText aria-hidden="true"/>
      <input aria-label={`Title for ${f.file.name}`} maxLength={200} value={f.title} disabled={disabled} onChange={e => onChange(files.map((x, j) => j === i ? {...x, title: e.target.value} : x))}/>
      <small>{f.file.name} · {Math.max(1, Math.round(f.file.size / 1024))} KB</small>
      <button type="button" aria-label={`Remove ${f.file.name}`} disabled={disabled} onClick={() => onChange(files.filter((_, j) => j !== i))}><Trash2 aria-hidden="true"/></button></li>)}</ul>}
    <label className={`pap-drop${disabled ? " is-disabled" : ""}`} onDragOver={e => e.preventDefault()} onDrop={e => { e.preventDefault(); if (!disabled) add(e.dataTransfer.files); }}>
      <Upload aria-hidden="true"/><strong>Upload documents</strong><small>Drop files here or click · PDF, images, Excel, Word · up to 10 MB each</small>
      <input type="file" multiple accept={ACCEPT} disabled={disabled} aria-label="Upload documents" onChange={e => { add(e.target.files); e.target.value = ""; }}/></label>
  </section>;
}

/** Upload pending files to Documents, linked to the saved record. Returns the names that failed. */
export async function uploadAttachments(files: PendingFile[], entity_type: string, entity_id: string, categoryCode: string, note: string) {
  if (!files.length) return [];
  const catalog = await documentsCatalog();
  const category = catalog.categories.find(c => c.code === categoryCode && c.is_active) || catalog.categories.find(c => c.code === "GENERAL" && c.is_active);
  if (!category) throw new Error("No document category is available. Ask an administrator to configure Documents.");
  const failed: string[] = [];
  for (const f of files) {
    if (f.file.size > (catalog.max_bytes || 10485760)) { failed.push(`${f.file.name} (over 10 MB)`); continue; }
    const title = (f.title.trim().length >= 3 ? f.title.trim() : f.file.name).slice(0, 200);
    const body = {title, description: "", category_id: category.id, entity_type, entity_id, classification: "standard", shared: false, issued_on: null, expires_on: null, reference: "", note};
    const data = new FormData(); data.append("metadata", JSON.stringify({...body, command_id: crypto.randomUUID()})); data.append("file", f.file);
    try { await api.request("/documents/upload", "POST", data); } catch { failed.push(f.file.name); }
  }
  return failed;
}
