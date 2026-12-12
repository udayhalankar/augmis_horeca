/* The RECLAIM Android app (apps/reclaim-android) shows these pages in a WebView, which cannot save blob downloads.
   It offers window.ReclaimAndroid.saveFile instead; elsewhere these helpers return false and the browser downloads as usual. */
type Bridge = {saveFile: (base64: string, type: string, name: string) => void};
const bridge = () => typeof window === "undefined" ? undefined : (window as unknown as {ReclaimAndroid?: Bridge}).ReclaimAndroid;

/** Saves the file through the Android app, if this page runs inside it. */
export async function saveInApp(blob: Blob, name: string): Promise<boolean> {
  const app = bridge(); if (!app) return false;
  const data = await new Promise<string>((done, fail) => { const r = new FileReader(); r.onload = () => done(String(r.result).split(",")[1] || ""); r.onerror = fail; r.readAsDataURL(blob); });
  app.saveFile(data, blob.type || "application/octet-stream", name); return true;
}
