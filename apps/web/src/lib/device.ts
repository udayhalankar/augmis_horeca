/* The phone, as NexaHORECA pages see it. Inside the NexaHORECA Android apps (Shop, Supplier, Staff) the app itself reads the
   location, because Android lets web pages served over plain http on a local network have none; in a browser the browser asks. */
import {useSyncExternalStore} from "react";
type Bridge = {app?: () => string; getLocation?: (id: string) => void; openSettings?: () => void};
type Done = (lat: number, lng: number, accuracy: number, error: string) => void;
declare global { interface Window { NexaAndroid?: Bridge; __nexaLocation?: (id: string, lat: number, lng: number, accuracy: number, error: string) => void } }

/** A position as the API takes it. */
export type DevicePosition = {latitude: number; longitude: number; accuracy_m: number; captured_at: string};

const bridge = () => typeof window !== "undefined" ? window.NexaAndroid : undefined;
/** Which NexaHORECA app the page is in ("shop", "supplier", "staff"), or "" in a browser. */
export const inApp = (): string => { try { return bridge()?.app?.() || ""; } catch { return ""; } };
const noSubscribe = () => () => {};
/** inApp() for rendering: "" on the server and in a browser, the app's name inside a NexaHORECA app. */
export const useInApp = (): string => useSyncExternalStore(noSubscribe, inApp, () => "");
export const DENIED = "Location is off for this app. Allow location in your phone's settings, then try again.";
export const canOpenSettings = () => !!bridge()?.openSettings;
export const openAppSettings = () => bridge()?.openSettings?.();

const waiting = new Map<string, Done>();

export function getDevicePosition(): Promise<DevicePosition> {
  return new Promise((resolve, reject) => {
    const done = (lat: number, lng: number, accuracy: number) => resolve({latitude: lat, longitude: lng, accuracy_m: accuracy, captured_at: new Date().toISOString()});
    const app = bridge();
    if (app?.getLocation) {
      const id = Math.random().toString(36).slice(2);
      const timer = setTimeout(() => { waiting.delete(id); reject(new Error("Your location could not be found. Go outdoors or near a window and try again.")); }, 30000);
      waiting.set(id, (lat, lng, accuracy, error) => { clearTimeout(timer); waiting.delete(id); if (error) reject(new Error(error === "denied" ? DENIED : error)); else done(lat, lng, accuracy); });
      window.__nexaLocation = (key, lat, lng, accuracy, error) => waiting.get(key)?.(lat, lng, accuracy, error);
      app.getLocation(id); return;
    }
    if (typeof window !== "undefined" && window.isSecureContext === false) { reject(new Error("This browser shares your location only on a secure (https) address. Use the NexaHORECA app.")); return; }
    if (typeof navigator === "undefined" || !navigator.geolocation) { reject(new Error("This device cannot share its location.")); return; }
    navigator.geolocation.getCurrentPosition(p => done(p.coords.latitude, p.coords.longitude, p.coords.accuracy),
      e => reject(new Error(e.code === e.PERMISSION_DENIED ? DENIED : "Your location could not be found. Go outdoors or near a window and try again.")),
      {enableHighAccuracy: true, timeout: 20000, maximumAge: 0});
  });
}
