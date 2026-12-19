"use client";
/* Scan a barcode, then see the product's stock in every warehouse and bin.
   The phone reads the barcode itself (Android's built-in barcode reader, through the browser's BarcodeDetector):
   live from the camera where the page may use it (https), or from a photo of the barcode (works on any server),
   or the code can be typed. Barcodes are matched to the product code (SKU) or name. */
import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import Link from "next/link";
import { Camera, ScanLine, Search, X } from "lucide-react";
import type { WmsBalance } from "@nexahoreca/api-client";
import { api } from "@/lib/api";
import { StockBalances } from "@/components/wms/stock-balances";
import "./barcode-scan.css";

type Found = { rawValue: string };
type Detector = { detect: (source: ImageBitmapSource) => Promise<Found[]> };
type DetectorClass = { new (options?: { formats?: string[] }): Detector; getSupportedFormats?: () => Promise<string[]> };
declare global { interface Window { BarcodeDetector?: DetectorClass } }

const FORMATS = ["ean_13", "ean_8", "upc_a", "upc_e", "code_128", "code_39", "code_93", "itf", "codabar", "qr_code", "data_matrix"];

async function makeDetector(): Promise<Detector | null> {
  const D = typeof window !== "undefined" ? window.BarcodeDetector : undefined;
  if (!D) return null;
  try {
    const supported = D.getSupportedFormats ? await D.getSupportedFormats() : FORMATS;
    const formats = FORMATS.filter((f) => supported.includes(f));
    return new D(formats.length ? { formats } : undefined);
  } catch { return null; }
}

export function BarcodeScan() {
  const [detector, setDetector] = useState<Detector | null | undefined>(undefined);   // undefined while checking
  const [live, setLive] = useState(false);
  const [code, setCode] = useState("");
  const [typed, setTyped] = useState("");
  const [items, setItems] = useState<WmsBalance[] | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const video = useRef<HTMLVideoElement>(null);
  const stream = useRef<MediaStream | null>(null);
  const canLive = typeof window !== "undefined" && window.isSecureContext && !!navigator.mediaDevices?.getUserMedia;

  useEffect(() => { let on = true; void makeDetector().then((d) => { if (on) setDetector(d); }); return () => { on = false; }; }, []);

  const lookUp = useCallback(async (value: string) => {
    const q = value.trim(); if (!q) return;
    setCode(q); setError(""); setBusy(true); setItems(null);
    try { setItems((await api.request<{ items: WmsBalance[] }>(`/wms/balances/paged?q=${encodeURIComponent(q)}&page=1&page_size=20`)).items); }
    catch (e) { setError(e instanceof Error ? e.message : "The stock could not be loaded."); }
    finally { setBusy(false); }
  }, []);

  const stop = useCallback(() => { stream.current?.getTracks().forEach((t) => t.stop()); stream.current = null; setLive(false); }, []);
  useEffect(() => stop, [stop]);

  async function startLive() {
    if (!detector) return;
    setError("");
    try {
      stream.current = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "environment" }, audio: false });
      setLive(true);
    } catch { setError("The camera could not be opened. Allow the camera for this app, or take a photo of the barcode instead."); }
  }
  useEffect(() => {   // once the video is on screen: read a frame about four times a second until a barcode is found
    if (!live || !detector || !video.current || !stream.current) return;
    const v = video.current; v.srcObject = stream.current; void v.play();
    let on = true;
    const tick = async () => {
      if (!on) return;
      try { if (v.readyState >= 2) { const found = await detector.detect(v); if (found[0]?.rawValue) { stop(); void lookUp(found[0].rawValue); return; } } } catch { /* try the next frame */ }
      setTimeout(() => void tick(), 250);
    };
    void tick();
    return () => { on = false; };
  }, [live, detector, lookUp, stop]);

  async function fromPhoto(file: File | undefined) {
    if (!file || !detector) return;
    setError(""); setBusy(true);
    try {
      const found = await detector.detect(await createImageBitmap(file));
      if (found[0]?.rawValue) await lookUp(found[0].rawValue);
      else setError("No barcode was found in the photo. Hold the phone steady, fill the frame with the barcode, and try again.");
    } catch { setError("The photo could not be read. Try again, or type the code."); }
    finally { setBusy(false); }
  }

  function submit(e: FormEvent) { e.preventDefault(); void lookUp(typed); }

  return <div className="bs-page">
    <div className="page-heading"><div><p className="eyebrow">WAREHOUSE</p><h1>Scan a barcode</h1><p className="muted">See a product&apos;s stock in every warehouse and bin.</p></div></div>
    <section className="panel bs-scan">
      {detector === undefined ? <p>Checking the camera…</p> : detector ? <>
        {live ? <div className="bs-live"><video ref={video} playsInline muted aria-label="Camera view: point at a barcode"/><span className="bs-frame" aria-hidden="true"/>
            <button type="button" className="button-secondary" onClick={stop}><X aria-hidden="true"/>Stop camera</button></div>
          : <div className="bs-actions">
            {canLive && <button type="button" className="button-primary" onClick={() => void startLive()}><ScanLine aria-hidden="true"/>Scan with camera</button>}
            <label className={canLive ? "button-secondary" : "button-primary"}><Camera aria-hidden="true"/>Take a photo of the barcode
              <input type="file" accept="image/*" capture="environment" hidden disabled={busy} onChange={(e) => { void fromPhoto(e.target.files?.[0]); e.target.value = ""; }}/></label>
          </div>}
      </> : <p className="muted">This browser cannot read barcodes. Type the code below, or use the NexaHORECA Staff app.</p>}
      <form className="bs-type" onSubmit={submit}><label>Or type the product code<input value={typed} onChange={(e) => setTyped(e.target.value)} placeholder="SKU, barcode or product name" inputMode="search" autoComplete="off"/></label>
        <button className="button-secondary" disabled={busy || !typed.trim()}><Search aria-hidden="true"/>Find</button></form>
    </section>
    {error && <p role="alert" className="error-message">{error}</p>}
    {busy && <p>Looking up {code}…</p>}
    {items && <section aria-label={`Stock for ${code}`}><h2>{code}</h2>
      {items.length ? <StockBalances balances={items}/> : <p className="muted">No stocked product matches “{code}”. Check the code, or look it up in <Link href="/masters">Master Data</Link>.</p>}</section>}
  </div>;
}
