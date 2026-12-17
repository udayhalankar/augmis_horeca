/* Where the phone is. In the RECLAIM Android app the app itself reads the location (web pages served over plain http on a
   local network may not), elsewhere the browser asks. Coordinates are rounded to about 10 cm. */
export type Spot = {lat: number; lng: number; accuracy: number};
type Done = (lat: number, lng: number, accuracy: number, error: string) => void;
type Bridge = {getLocation?: (id: string) => void; openSettings?: () => void};
declare global { interface Window { ReclaimAndroid?: Bridge; __reclaimLocation?: (id: string, lat: number, lng: number, accuracy: number, error: string) => void } }

const waiting = new Map<string, Done>();
const round = (x: number) => Math.round(x * 1e6) / 1e6;
const spot = (lat: number, lng: number, accuracy: number): Spot => ({lat: round(lat), lng: round(lng), accuracy: Math.min(100000, Math.round(accuracy || 0))});
export const DENIED = "Location is off for SevaSutra. Allow location for SevaSutra in your phone's settings, then try again.";
export const OLD_APP = "Install the latest SevaSutra app to share your location. Phone browsers, and older versions of the app, cannot share it with this test server.";
/** In the app: opens RECLAIM's page in the phone's settings (to switch location on). */
export const canOpenSettings = () => typeof window !== "undefined" && !!window.ReclaimAndroid?.openSettings;
export const openAppSettings = () => window.ReclaimAndroid?.openSettings?.();

export function getLocation(): Promise<Spot> {
  return new Promise((resolve, reject) => {
    const bridge = typeof window !== "undefined" ? window.ReclaimAndroid : undefined;
    if (bridge?.getLocation) {
      const id = Math.random().toString(36).slice(2);
      const timer = setTimeout(() => { waiting.delete(id); reject(new Error("Your location could not be found. Go outdoors or near a window and try again.")); }, 30000);
      waiting.set(id, (lat, lng, accuracy, error) => { clearTimeout(timer); waiting.delete(id); if (error) reject(new Error(error === "denied" ? DENIED : error)); else resolve(spot(lat, lng, accuracy)); });
      window.__reclaimLocation = (key, lat, lng, accuracy, error) => waiting.get(key)?.(lat, lng, accuracy, error);
      bridge.getLocation(id); return;
    }
    if (typeof window !== "undefined" && window.isSecureContext === false) { reject(new Error(OLD_APP)); return; }   // browsers allow location only on https
    if (typeof navigator === "undefined" || !navigator.geolocation) { reject(new Error("This browser cannot share your location. Use the SevaSutra app or another browser.")); return; }
    navigator.geolocation.getCurrentPosition(p => resolve(spot(p.coords.latitude, p.coords.longitude, p.coords.accuracy)),
      e => reject(new Error(e.code === e.PERMISSION_DENIED ? DENIED : "Your location could not be found. Go outdoors or near a window and try again.")),
      {enableHighAccuracy: true, timeout: 20000, maximumAge: 30000});
  });
}

export const mapLink = (lat: string | number, lng: string | number) => `https://www.openstreetmap.org/?mlat=${lat}&mlon=${lng}#map=17/${lat}/${lng}`;

/** The location if it comes quickly, otherwise nothing: for places where sharing is optional. */
export const tryLocation = (ms = 8000): Promise<Spot | null> =>
  Promise.race([getLocation().catch(() => null), new Promise<null>(done => setTimeout(() => done(null), ms))]);
