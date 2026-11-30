/** Display formatting shared by every screen. Presentation only — never feed results back to the API. */

export type Tone = 'success' | 'warning' | 'danger' | 'info' | 'accent' | 'violet' | 'neutral';

const LOCALE = 'en-IN';
const RAW_DECIMAL = /^-?\d+\.\d+$/;
const GROUPED_NUMBER = /^-?\d{1,3}(,\d{2,3})+(\.\d+)?$/;
const CURRENCY = /^(INR|₹)\s?(-?[\d,]*\d(?:\.\d+)?)$/;
const ISO_DATE = /^\d{4}-\d{2}-\d{2}$/;
const ISO_DATETIME = /^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(:\d{2}(\.\d+)?)?(Z|[+-]\d{2}:?\d{2})?$/;

/** Significant fraction digits after trimming trailing zeros, capped. */
function fractionDigits(raw: string, cap = 3) {
  const fraction = raw.split('.')[1]?.replace(/0+$/, '') ?? '';
  return Math.min(fraction.length, cap);
}

/** "6000.000000" → "6,000"; "118.5000" → "118.50"; "0.1250" → "0.125". */
export function formatNumber(value: unknown, {money = false}: {money?: boolean} = {}): string {
  if (value === null || value === undefined || value === '') return '—';
  const raw = String(value).replace(/,/g, '').trim();
  const number = Number(raw);
  if (!Number.isFinite(number)) return String(value);
  const digits = fractionDigits(raw);
  const minimum = money || digits > 0 ? 2 : 0;
  return number.toLocaleString(LOCALE, {minimumFractionDigits: Math.min(minimum, 3), maximumFractionDigits: Math.max(minimum, digits)});
}

/** "350.0000" → "₹350.00". */
export function formatMoney(value: unknown, currency = 'INR'): string {
  if (value === null || value === undefined || value === '') return '—';
  const number = Number(String(value).replace(/,/g, ''));
  if (!Number.isFinite(number)) return String(value);
  try {
    return number.toLocaleString(LOCALE, {style: 'currency', currency, minimumFractionDigits: 2, maximumFractionDigits: 2});
  } catch {
    return `${currency} ${formatNumber(number, {money: true})}`;
  }
}

export function formatDate(value: unknown): string {
  if (!value) return '—';
  const text = String(value);
  const date = ISO_DATE.test(text) ? new Date(`${text}T00:00:00`) : new Date(text);
  if (Number.isNaN(date.getTime())) return text;
  return date.toLocaleDateString(LOCALE, {day: '2-digit', month: 'short', year: 'numeric'});
}

/** Date and time in the viewer's local time zone, with a short zone label (e.g. "29 Nov 2026, 8:57 pm GMT+3"). */
export function formatLocalTime(value: unknown): string {
  if (!value) return '—';
  const date = new Date(String(value));
  if (Number.isNaN(date.getTime())) return String(value);
  return date.toLocaleString(LOCALE, {day: '2-digit', month: 'short', year: 'numeric', hour: 'numeric', minute: '2-digit', timeZoneName: 'short'});
}

/** The viewer's IANA time zone, e.g. "Asia/Dubai". */
export function localTimeZone(): string {
  try { return Intl.DateTimeFormat().resolvedOptions().timeZone || 'Asia/Kolkata'; } catch { return 'Asia/Kolkata'; }
}

export function formatDateTime(value: unknown): string {
  if (!value) return '—';
  const date = new Date(String(value));
  if (Number.isNaN(date.getTime())) return String(value);
  return date.toLocaleString(LOCALE, {day: '2-digit', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit', hour12: false});
}

/** "partially_received" → "Partially received"; "PURCHASE_ORDER" → "Purchase order". */
export function humanize(value: unknown): string {
  if (value === null || value === undefined || value === '') return '—';
  const text = String(value).replace(/[_]+/g, ' ').replace(/\s+/g, ' ').trim();
  if (!text) return '—';
  const lower = text === text.toUpperCase() ? text.toLowerCase() : text;
  return lower.charAt(0).toUpperCase() + lower.slice(1);
}

const TONES: Record<string, Tone> = {};
const assign = (tone: Tone, words: string) => words.split(' ').forEach(word => {TONES[word] = tone;});
assign('success', 'approved active completed complete posted paid delivered received awarded matched reconciled accepted verified fulfilled settled published confirmed passed resolved done success succeeded enabled available in_stock qualified won signed cleared packed picked collected allocated covered saved valid healthy ready synced connected');
assign('info', 'open submitted in_progress processing sent scheduled upcoming dispatched shipped in_transit new issued planned invited assigned started out_for_delivery ordered quoted released');
assign('warning', 'pending on_hold hold partial review in_review needs_review requested backorder unverified paused returned awaiting expiring due warning short low partially_paid partially_received partially_delivered partially_shipped pending_approval revalidation escalated rescheduled');
assign('danger', 'rejected cancelled canceled failed overdue expired blocked suspended error declined lost disputed void voided breached terminated critical missing exception mismatch unmatched');
assign('accent', 'live running active_live clock');
assign('neutral', 'draft inactive closed archived other not_started none unknown withdrawn disabled superseded skipped ended');

/** Tone for a status-like value, or null when the value is not a known status. */
export function statusTone(value: unknown): Tone | null {
  if (value === null || value === undefined) return null;
  const key = String(value).trim().toLowerCase().replace(/[\s-]+/g, '_');
  if (!key || key.length > 32 || !/^[a-z_]+$/.test(key)) return null;
  if (TONES[key]) return TONES[key];
  if (/^(partially|awaiting|pending)_/.test(key)) return 'warning';
  if (/_(failed|rejected|cancelled|expired|overdue)$/.test(key)) return 'danger';
  if (/_(approved|completed|posted|paid|received|verified)$/.test(key)) return 'success';
  if (/_(pending|review|requested)$/.test(key)) return 'warning';
  return null;
}

/** Objects and arrays as short readable text instead of raw JSON. */
export function readable(value: unknown, depth = 0): string {
  if (value === null || value === undefined || value === '') return '—';
  if (typeof value === 'boolean') return value ? 'Yes' : 'No';
  if (typeof value === 'number') return formatNumber(value);
  if (typeof value === 'string') return looksLikeDateTime(value) ? formatDateTime(value) : RAW_DECIMAL.test(value) ? formatNumber(value) : value;
  if (Array.isArray(value)) return value.length ? value.map(item => readable(item, depth + 1)).join(', ') : '—';
  if (typeof value === 'object') {
    const entries = Object.entries(value as Record<string, unknown>).filter(([, item]) => item !== null && item !== undefined && item !== '');
    if (!entries.length) return '—';
    if (depth > 1) return `${entries.length} fields`;
    return entries.map(([key, item]) => `${humanize(key)}: ${readable(item, depth + 1)}`).join(' · ');
  }
  return String(value);
}

export function looksLikeDateTime(text: string) { return ISO_DATETIME.test(text); }

/** How the auto-formatting table treats one raw text cell. */
export type CellFormat = {text: string; kind: 'number' | 'money' | 'date' | 'status' | 'code' | 'empty' | 'text'; tone?: Tone; negative?: boolean; zero?: boolean};

const COUNT_HEADING = /\b(qty|quantity|amount|total|value|price|cost|balance|stock|available|committed|gross|net|on hand|reserved|count|units|bids?|savings|difference|closing|opening|paid|due|outstanding|limit|exposure|debit|credit|tax|gst amount|weight|volume)\b/i;
const MONEY_HEADING = /\b(amount|price|cost|value|closing|opening|balance|paid|due|outstanding|limit|exposure|debit|credit|savings|difference|baseline|bid|invoice total|net|gross amount|tax amount|₹|inr)\b/i;
const CODE = /^[A-Z][A-Z0-9]{1,}(?:[-_/][A-Z0-9]+)+$/;

export function formatCell(raw: string, heading = ''): CellFormat {
  const text = raw.trim();
  if (!text || text === '—' || text === '-' || text === '–') return {text: raw, kind: 'empty'};
  const currency = CURRENCY.exec(text);
  if (currency) {
    const amount = currency[2].replace(/,/g, '');
    return {text: formatMoney(amount), kind: 'money', negative: Number(amount) < 0, zero: Number(amount) === 0};
  }
  if (RAW_DECIMAL.test(text)) {
    const number = Number(text);
    return {text: formatNumber(text, {money: MONEY_HEADING.test(heading) && !/qty|quantity|stock|units/i.test(heading)}), kind: 'number', negative: number < 0, zero: number === 0};
  }
  if (/^-?\d+$/.test(text) && text.length <= 15) {
    const number = Number(text);
    const grouped = COUNT_HEADING.test(heading) && Math.abs(number) >= 1000 ? number.toLocaleString(LOCALE) : text;
    return {text: grouped, kind: COUNT_HEADING.test(heading) || text.length <= 4 ? 'number' : 'text', negative: number < 0, zero: number === 0};
  }
  if (GROUPED_NUMBER.test(text)) return {text: raw, kind: 'number', negative: text.startsWith('-')};
  if (ISO_DATETIME.test(text)) return {text: formatDateTime(text), kind: 'date'};
  if (ISO_DATE.test(text)) return {text: formatDate(text), kind: 'date'};
  const tone = statusTone(text);
  if (tone) return {text: text.replace(/_/g, ' '), kind: 'status', tone};
  if (CODE.test(text) && text.length <= 40) return {text: raw, kind: 'code'};
  return {text: raw, kind: 'text'};
}
