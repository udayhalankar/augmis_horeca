"use client";
/* Takes a live photo with the device's front camera (no gallery). Where the browser cannot open the camera, it falls back to the
   phone's own camera picker. The photo stays in memory until the caller uploads it. */
import {useCallback, useEffect, useRef, useState} from "react";
import {Camera, RotateCcw} from "lucide-react";

export function LivePhoto({onChange}: {onChange: (photo: Blob | null) => void}) {
  const video = useRef<HTMLVideoElement>(null); const stream = useRef<MediaStream | null>(null); const fallback = useRef<HTMLInputElement>(null);
  const [state, setState] = useState<"idle" | "starting" | "live" | "taken" | "blocked">("idle"); const [preview, setPreview] = useState("");
  const stop = useCallback(() => { stream.current?.getTracks().forEach(t => t.stop()); stream.current = null; }, []);
  useEffect(() => () => { stop(); }, [stop]);
  useEffect(() => () => { if (preview) URL.revokeObjectURL(preview); }, [preview]);
  async function start() {
    setState("starting");
    try {
      stream.current = await navigator.mediaDevices.getUserMedia({video: {facingMode: "user", width: {ideal: 960}, height: {ideal: 960}}, audio: false});
      if (video.current) { video.current.srcObject = stream.current; await video.current.play(); }
      setState("live");
    } catch { stop(); setState("blocked"); }
  }
  function take() {
    const v = video.current; if (!v || !v.videoWidth) return;
    const canvas = document.createElement("canvas"); canvas.width = v.videoWidth; canvas.height = v.videoHeight;
    canvas.getContext("2d")!.drawImage(v, 0, 0);
    canvas.toBlob(blob => { if (!blob) return; stop(); setPreview(URL.createObjectURL(blob)); setState("taken"); onChange(blob); }, "image/jpeg", 0.9);
  }
  function retake() { setPreview(""); onChange(null); void start(); }
  return <div className="rcl-live">
    <div className="rcl-live-frame">
      {/* eslint-disable-next-line @next/next/no-img-element -- an in-memory photo */}
      {state === "taken" ? <img src={preview} alt="Your live photo"/> : <video ref={video} playsInline muted aria-label="Camera" hidden={state !== "live"}/>}
      {(state === "idle" || state === "starting") && <div className="rcl-live-empty"><Camera aria-hidden="true"/><span>Look at the camera in good light. Remove sunglasses and caps.</span></div>}
      {state === "blocked" && <div className="rcl-live-empty"><Camera aria-hidden="true"/><span>The camera could not be opened. Allow camera access in your browser, or use your phone&apos;s camera.</span></div>}
    </div>
    <div className="rcl-row">
      {(state === "idle" || state === "starting") && <button type="button" className="button-primary" disabled={state === "starting"} onClick={() => void start()}><Camera aria-hidden="true"/>Open camera</button>}
      {state === "live" && <button type="button" className="button-primary" onClick={take}><Camera aria-hidden="true"/>Take photo</button>}
      {state === "taken" && <button type="button" className="button-secondary" onClick={retake}><RotateCcw aria-hidden="true"/>Retake</button>}
      {state === "blocked" && <><button type="button" className="button-secondary" onClick={() => void start()}>Try again</button>
        <button type="button" className="button-primary" onClick={() => fallback.current?.click()}><Camera aria-hidden="true"/>Use phone camera</button></>}
      <input ref={fallback} type="file" hidden accept="image/*" capture="user" aria-label="Take a photo with the phone camera"
        onChange={e => { const f = e.target.files?.[0]; if (f) { setPreview(URL.createObjectURL(f)); setState("taken"); onChange(f); } }}/>
    </div>
  </div>;
}

/** Uploads the live photo for the signed-in account (it replaces an earlier one while that is still allowed). */
export async function uploadLivePhoto(photo: Blob) {
  const form = new FormData(); form.append("file", photo, "live-photo.jpg");
  const r = await fetch("/api/reclaim/portal/documents?kind=selfie", {method: "POST", body: form});
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).error?.message || "Your photo could not be saved. Try again.");
}

const CODES = "AF AX AL DZ AS AD AO AI AQ AG AR AM AW AU AT AZ BS BH BD BB BY BE BZ BJ BM BT BO BQ BA BW BV BR IO BN BG BF BI CV KH CM CA KY CF TD CL CN CX CC CO KM CG CD CK CR CI HR CU CW CY CZ DK DJ DM DO EC EG SV GQ ER EE SZ ET FK FO FJ FI FR GF PF TF GA GM GE DE GH GI GR GL GD GP GU GT GG GN GW GY HT HM VA HN HK HU IS IN ID IR IQ IE IM IL IT JM JP JE JO KZ KE KI KP KR KW KG LA LV LB LS LR LY LI LT LU MO MG MW MY MV ML MT MH MQ MR MU YT MX FM MD MC MN ME MS MA MZ MM NA NR NP NL NC NZ NI NE NG NU NF MK MP NO OM PK PW PS PA PG PY PE PH PN PL PT PR QA RE RO RU RW BL SH KN LC MF PM VC WS SM ST SA SN RS SC SL SG SX SK SI SB SO ZA GS SS ES LK SD SR SJ SE CH SY TW TJ TZ TH TL TG TK TO TT TN TR TM TC TV UG UA AE GB US UM UY UZ VU VE VN VG VI WF EH YE ZM ZW".split(" ");
const names = typeof Intl !== "undefined" && "DisplayNames" in Intl ? new Intl.DisplayNames(["en"], {type: "region"}) : null;
export const countryName = (code: string) => names?.of(code) || code;
/** India first, then the countries where most NRIs live, then everyone else A–Z. */
export const COUNTRIES: [string, string][] = (() => {
  const first = ["IN", "AE", "US", "GB", "SA", "CA", "AU", "SG", "QA", "KW", "OM", "BH", "NZ", "DE", "MY"];
  const rest = CODES.filter(c => !first.includes(c)).map(c => [c, countryName(c)] as [string, string]).sort((a, b) => a[1].localeCompare(b[1]));
  return [...first.map(c => [c, countryName(c)] as [string, string]), ...rest];
})();
