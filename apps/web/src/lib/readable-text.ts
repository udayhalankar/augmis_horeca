import {auctionInstant} from '@nexahoreca/shared';
import {formatDateTime, formatLocalTime, formatMoney, formatNumber} from './format';

/** Formats raw API values that appear inside running text anywhere in the workspace:
 *  "15351.3300 INR" → "₹15,351.33", "3500.000000" → "3,500", ISO timestamps → "27 Nov 2026, 14:05".
 *  Only unambiguous raw database shapes are touched (3+ decimal places, INR amounts, ISO timestamps). */

const SKIP = 'input,textarea,select,option,pre,code,script,style,svg,kbd,.monospace,.location-picker,.no-format,[contenteditable]';
const MONEY_BEFORE = /(?:INR|₹)\s?(-?\d[\d,]*\.\d+|-?\d+)(?![\d.])/g;
const MONEY_AFTER = /(?<![\w.,])(-?\d[\d,]*\.\d+|-?\d+)\s?INR\b/g;
const RAW_DECIMAL = /(?<![\w.,/:-])(-?\d+\.\d{3,})(?![\w.])/g;
const ISO_DATETIME = /\b\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:?\d{2})?/g;
const MONTHS: Record<string, string> = {Jan: '01', Feb: '02', Mar: '03', Apr: '04', May: '05', Jun: '06', Jul: '07', Aug: '08', Sep: '09', Oct: '10', Nov: '11', Dec: '12'};
/** Server-written times such as "29 Nov 2026, 20:57 (Asia/Kolkata)" are shown in the viewer's local time. */
const ZONED_TIME = /\b(\d{1,2}) (Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec) (\d{4}), (\d{2}):(\d{2}) \(([A-Za-z]+\/[A-Za-z_]+)\)/g;
const COORDINATES = /-?\d{1,3}\.\d{4,},\s*-?\d{1,3}\.\d{4,}/;

const formatted = new WeakMap<Text, string>();

export function readableText(text: string): string {
  if (COORDINATES.test(text)) return text;
  return text
    .replace(MONEY_BEFORE, (_, amount: string) => formatMoney(amount.replace(/,/g, '')))
    .replace(MONEY_AFTER, (_, amount: string) => formatMoney(amount.replace(/,/g, '')))
    .replace(RAW_DECIMAL, (_, number: string) => formatNumber(number))
    .replace(ISO_DATETIME, match => formatDateTime(match))
    .replace(ZONED_TIME, (match, day: string, month: string, year: string, hour: string, minute: string, zone: string) => {
      try { return formatLocalTime(auctionInstant(`${year}-${MONTHS[month]}-${day.padStart(2, '0')}T${hour}:${minute}`, zone)); } catch { return match; }
    });
}

function formatNode(node: Text) {
  if (formatted.get(node) === node.data) return;
  const parent = node.parentElement;
  if (!parent || parent.closest(SKIP)) return;
  const data = node.data;
  if (!/\d/.test(data)) return;
  const next = readableText(data);
  if (next !== data) node.data = next;
  formatted.set(node, node.data);
}

function walk(root: Node) {
  if (root.nodeType === Node.TEXT_NODE) { formatNode(root as Text); return; }
  if (root.nodeType !== Node.ELEMENT_NODE) return;
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  for (let node = walker.nextNode(); node; node = walker.nextNode()) formatNode(node as Text);
}

/** Keep a container's text readable as React renders and updates it. Returns a disconnect function. */
export function observeReadableText(root: HTMLElement): () => void {
  walk(root);
  const pending = new Set<Node>();
  let frame = 0;
  const observer = new MutationObserver(records => {
    for (const record of records) {
      if (record.type === 'characterData') pending.add(record.target);
      else record.addedNodes.forEach(node => pending.add(node));
    }
    cancelAnimationFrame(frame);
    frame = requestAnimationFrame(() => { const nodes = [...pending]; pending.clear(); nodes.forEach(walk); });
  });
  observer.observe(root, {childList: true, subtree: true, characterData: true});
  return () => { observer.disconnect(); cancelAnimationFrame(frame); };
}
