/* RECLAIM's look: a colour for each service group and an icon for each service, so people find things at a glance. */
import {AudioLines, Baby, Briefcase, CalendarHeart, DoorOpen, Droplet, Droplets, FileSearch, Flame, Flower2, HandHeart, HandHelping, HeartHandshake, House,
  IndianRupee, Landmark, Orbit, Package, Shell, Soup, Sparkles, Sun, Waves, type LucideIcon} from "lucide-react";
import {useSyncExternalStore} from "react";

export const GROUP: Record<string, {icon: LucideIcon; tone: string}> = {
  business: {icon: Briefcase, tone: "blue"}, temple: {icon: Landmark, tone: "saffron"}, ancestral: {icon: Droplets, tone: "teal"},
  shanti: {icon: Orbit, tone: "violet"}, home: {icon: House, tone: "rose"}, family: {icon: HeartHandshake, tone: "green"}, other: {icon: Sparkles, tone: "slate"},
};

const SERVICE: Record<string, LucideIcon> = {
  "payment-follow-up": IndianRupee, "errands-inspections": FileSearch,
  "temple-abhishek": Flame, rudrabhishek: Droplet, "satyanarayan-pooja": Sun, "archana-sankalp": Flower2, annadaan: Soup, "prasad-delivery": Package,
  shraddh: Flame, "tarpan-pind-daan": Droplets, "narayan-nagbali": Waves, "asthi-visarjan": Waves, punyatithi: CalendarHeart,
  "kaal-sarp-pooja": Shell, "navagraha-shanti": Orbit, "mahamrityunjay-jaap": AudioLines,
  "griha-pravesh": DoorOpen, havan: Flame, "family-ceremony": Baby,
  "elder-visit": HandHeart, "elder-escort": HandHelping, "property-check": House,
};

export const serviceIcon = (code: string | undefined, category: string): LucideIcon => (code && SERVICE[code]) || (GROUP[category] || GROUP.other).icon;
export const tone = (category: string) => (GROUP[category] || GROUP.other).tone;

/** A rounded, coloured tile with the icon in it. */
export function IconTile({icon: Icon, tone: t, size = "md"}: {icon: LucideIcon; tone: string; size?: "sm" | "md" | "lg"}) {
  return <span className={`rcl-tile is-${t} is-${size}`} aria-hidden="true"><Icon/></span>;
}

/* Themes: a choice kept on this device. Grey is the default. */
export const THEMES = [{id: "grey", name: "Grey"}, {id: "teal", name: "Teal"}, {id: "namaste", name: "Namaste"}, {id: "orange", name: "Orange"}, {id: "blue", name: "Blue"}] as const;
export type Theme = typeof THEMES[number]["id"];
const listeners = new Set<() => void>();
const readTheme = (): Theme => { try { const t = localStorage.getItem("rcl-theme"); return THEMES.some(x => x.id === t) ? t as Theme : "grey"; } catch { return "grey"; } };
const subscribe = (fn: () => void) => { listeners.add(fn); window.addEventListener("storage", fn); return () => { listeners.delete(fn); window.removeEventListener("storage", fn); }; };
export const useTheme = () => useSyncExternalStore(subscribe, readTheme, () => "grey" as Theme);
export function setTheme(t: Theme) { try { localStorage.setItem("rcl-theme", t); } catch { /* private mode: the choice lasts until the page closes */ } listeners.forEach(fn => fn()); }

/** Swatches to choose how SevaSutra looks. */
export function ThemePicker() {
  const theme = useTheme();
  return <fieldset className="rcl-themes"><legend>Theme</legend>
    {THEMES.map(t => <label key={t.id} className={theme === t.id ? "is-on" : undefined}>
      <input type="radio" name="rcl-theme" value={t.id} checked={theme === t.id} onChange={() => setTheme(t.id)}/>
      <span className={`rcl-swatch is-${t.id}`} aria-hidden="true"/>{t.name}</label>)}</fieldset>;
}
