"use client";
import {useEffect, useId, useLayoutEffect, useRef, useState, type ReactNode} from 'react';
import {ChevronLeft, ChevronRight, ChevronsLeft, ChevronsRight, Columns3, Inbox} from 'lucide-react';
import {formatCell} from '@/lib/format';

/** Rows shown per page in every table unless a table opts out. */
export const TABLE_PAGE_SIZE = 10;
/** Data columns shown by default; the rest are available from the Columns menu. Action columns always show. */
export const MAX_DEFAULT_COLUMNS = 6;

const FORMATTED = new WeakMap<Text, string>();
const RAW = new WeakMap<Text, string>();

/** Format one element that holds a single raw text value (a table cell or a record field).
 * Returns null when the element renders richer content, which is then left untouched. */
export function formatValueCell(cell: HTMLElement, heading = '') {
  const only = cell.childNodes.length === 1 ? cell.firstChild : null;
  if (!only || only.nodeType !== Node.TEXT_NODE) {
    if (cell.dataset.tone) delete cell.dataset.tone;
    cell.classList.remove('is-num', 'is-date', 'is-code', 'is-empty', 'is-zero', 'is-negative');
    return null;
  }
  const node = only as Text;
  const source = FORMATTED.get(node) === node.data ? RAW.get(node) ?? node.data : node.data;
  RAW.set(node, source);
  const format = formatCell(source, heading);
  if (node.data !== format.text) node.data = format.text;
  FORMATTED.set(node, node.data);
  cell.classList.toggle('is-num', format.kind === 'number' || format.kind === 'money');
  cell.classList.toggle('is-date', format.kind === 'date');
  cell.classList.toggle('is-code', format.kind === 'code');
  cell.classList.toggle('is-empty', format.kind === 'empty');
  cell.classList.toggle('is-zero', !!format.zero);
  cell.classList.toggle('is-negative', !!format.negative);
  if (format.tone) cell.dataset.tone = format.tone; else if (cell.dataset.tone) delete cell.dataset.tone;
  return format;
}

/** Present raw API text in table cells as readable values: numbers, money, dates,
 * statuses and codes. Only cells holding plain text are touched; cells that
 * render components, links or buttons keep their own presentation. */
function enhance(table: HTMLTableElement) {
  const headings = [...table.querySelectorAll<HTMLTableCellElement>(':scope > thead th')].map(th => th.textContent || '');
  const numericColumns = new Map<number, {numbers: number; values: number}>();
  for (const row of table.tBodies[0]?.rows || []) {
    [...row.cells].forEach((cell, column) => {
      if (cell.tagName !== 'TD') return;
      const format = formatValueCell(cell, headings[column]);
      if (!format) return;
      const stats = numericColumns.get(column) || {numbers: 0, values: 0};
      if (format.kind !== 'empty') stats.values++;
      if (format.kind === 'number' || format.kind === 'money') stats.numbers++;
      numericColumns.set(column, stats);
    });
  }
  table.querySelectorAll<HTMLTableCellElement>(':scope > thead th').forEach((th, column) => {
    const stats = numericColumns.get(column);
    th.classList.toggle('is-num', !!stats && stats.values > 0 && stats.numbers === stats.values);
  });
}

/** Cell text as rendered by React (before display formatting), used to recognise rows. */
const RAW_TEXT = (cell: HTMLTableCellElement) => {
  const only = cell.childNodes.length === 1 && cell.firstChild?.nodeType === Node.TEXT_NODE ? cell.firstChild as Text : null;
  return (only ? RAW.get(only) ?? only.data : cell.textContent || '').trim();
};

/** Body rows grouped into records: a full-width detail row stays with the row above it. */
function records(table: HTMLTableElement) {
  const groups: HTMLTableRowElement[][] = [];
  for (const row of table.tBodies[0]?.rows || []) {
    const detail = groups.length > 0 && row.cells.length === 1 && row.cells[0].colSpan > 1;
    if (detail) groups[groups.length - 1].push(row); else groups.push([row]);
  }
  return groups;
}

export type TableSort = {column: string; direction: 'asc' | 'desc'};

/** A comparable value for a cell: numbers (₹ and Indian digit grouping allowed) and dates sort as such, blanks last. */
function sortValue(cell: HTMLTableCellElement | undefined): {blank: boolean; num: number | null; text: string} {
  const text = (cell ? RAW_TEXT(cell) : '').replace(/\s+/g, ' ').trim();
  if (!text || text === '—' || text === '-') return {blank: true, num: null, text: ''};
  const plain = text.replace(/^[₹$]\s?/, '').replace(/,/g, '').replace(/%$/, '');
  if (/^-?\d+(\.\d+)?$/.test(plain)) return {blank: false, num: Number(plain), text};
  if (/^\d{4}-\d{2}-\d{2}/.test(text) && !Number.isNaN(Date.parse(text))) return {blank: false, num: Date.parse(text), text};
  return {blank: false, num: null, text: text.toLowerCase()};
}

/** Reorder body records by one column. Rows are moved within their own tbody only, so React keeps working with the same nodes. */
function sortRows(table: HTMLTableElement, column: number, direction: 'asc' | 'desc') {
  const body = table.tBodies[0];
  if (!body) return;
  const groups = records(table);
  const keyed = groups.map((group, index) => ({group, index, value: sortValue(group[0].cells[column])}));
  const sign = direction === 'asc' ? 1 : -1;
  keyed.sort((a, b) => {
    if (a.value.blank !== b.value.blank) return a.value.blank ? 1 : -1;
    const diff = a.value.num !== null && b.value.num !== null ? a.value.num - b.value.num : a.value.text.localeCompare(b.value.text, 'en-IN', {numeric: true});
    return diff ? diff * sign : a.index - b.index;
  });
  if (keyed.every((item, index) => item.index === index)) return;
  for (const {group} of keyed) for (const row of group) body.appendChild(row);
}

/** Keep native table markup for screen readers and contain wide records on small screens.
 * Long tables are paged ({@link TABLE_PAGE_SIZE} rows) with a pager under the table. */
export function DataTable({children, label = 'Records', className = '', pageSize = TABLE_PAGE_SIZE, sort: serverSort, onSort}: {children: ReactNode; label?: string; className?: string; pageSize?: number;
  /** For tables sorted by the server: the current sort, and what to do when a heading is clicked. Without these, rows are sorted here. */
  sort?: TableSort | null; onSort?: (sort: TableSort) => void}) {
  const table = useRef<HTMLTableElement>(null);
  const [localSort, setLocalSort] = useState<TableSort | null>(null);
  const sort = onSort ? serverSort ?? null : localSort;
  const [page, setPage] = useState(1);
  const [total, setTotal] = useState(0);
  const [serverPaged, setServerPaged] = useState(false);
  const seenRows = useRef(new Set<string>());
  const seeded = useRef(false);
  const [columns, setColumns] = useState<{names: string[]; actions: number[]}>({names: [], actions: []});
  const storageKey = `nx.columns.${label}`;
  const [chosen, setChosen] = useState<string[] | null>(() => {
    if (typeof window === 'undefined') return null;
    try {const saved = window.localStorage.getItem(storageKey); return saved ? JSON.parse(saved) as string[] : null;} catch {return null;}
  });
  const scope = useId();
  const [tip, setTip] = useState<{text: string; left: number; top: number} | null>(null);
  const tipCell = useRef<HTMLElement | null>(null);
  /** Show the full text of a truncated cell while hovering it. */
  const hover = (target: EventTarget) => {
    const cell = (target as Element).closest?.('td') as HTMLTableCellElement | null;
    if (cell === tipCell.current) return;
    tipCell.current = cell;
    if (!cell || !cell.closest('.ui-data-table')) {setTip(null); return;}
    const truncated = [cell, ...cell.querySelectorAll<HTMLElement>(':scope > *')].some(element => element.scrollWidth > element.clientWidth + 1);
    const text = (cell.innerText || '').replace(/\s+/g, ' ').trim();
    if (!truncated || !text) {setTip(null); return;}
    const rect = cell.getBoundingClientRect();
    setTip({text, left: Math.max(8, Math.min(rect.left, window.innerWidth - 376)), top: rect.bottom + 6});
  };
  const clearTip = () => {tipCell.current = null; setTip(null);};

  useLayoutEffect(() => {
    const element = table.current;
    if (!element) return;
    const paginate = () => {
      const groups = records(element);
      const pages = pageSize > 0 ? Math.max(1, Math.ceil(groups.length / pageSize)) : 1;
      // A row that appears after the first load (a record just created) is brought into view and highlighted.
      const seen = seenRows.current;
      const identity = (row: HTMLTableRowElement) => [...row.cells].slice(0, 2).map(cell => RAW_TEXT(cell)).join('|');
      const keys = groups.map(group => identity(group[0]));
      const fresh = seeded.current ? keys.findIndex(key => !seen.has(key)) : -1;
      const freshAll = fresh >= 0 && keys.every(key => !seen.has(key));
      keys.forEach(key => seen.add(key));
      seeded.current = seeded.current || groups.length > 0;
      let current = Math.min(page, pages);
      if (fresh >= 0 && !freshAll && pageSize > 0) {
        current = Math.floor(fresh / pageSize) + 1;
        const row = groups[fresh][0];
        row.classList.add('is-new');
        setTimeout(() => row.classList.remove('is-new'), 2400);
      }
      groups.forEach((group, index) => {
        const hidden = pageSize > 0 && (index < (current - 1) * pageSize || index >= current * pageSize);
        group.forEach(row => {if (row.hidden !== hidden) row.hidden = hidden;});
      });
      setTotal(previous => previous === groups.length ? previous : groups.length);
      const paged = !!element.closest('.panel, section, .ui-tab-panel')?.querySelector('.pagination, nav.ui-pagination:not(.ui-table-pager)');
      setServerPaged(previous => previous === paged ? previous : paged);
      if (current !== page) setPage(current);
    };
    const measureColumns = () => {
      const names = [...element.querySelectorAll<HTMLTableCellElement>(':scope > thead > tr:first-child > th')].map((th, index) => (th.textContent || '').trim() || `Column ${index + 1}`);
      const body = [...(element.tBodies[0]?.rows || [])].filter(row => row.cells.length === names.length);
      const actions = names.map((name, index) => /^(actions?|column \d+|options?)$/i.test(name) || (body.length > 0 && body.every(row => !!row.cells[index]?.querySelector('button, a'))) ? index : -1).filter(index => index >= 0);
      setColumns(previous => previous.names.join('|') === names.join('|') && previous.actions.join() === actions.join() ? previous : {names, actions});
    };
    const headings = () => [...element.querySelectorAll<HTMLTableCellElement>(':scope > thead > tr:first-child > th')];
    const markSort = () => headings().forEach((th, index) => {
      const name = (th.textContent || '').trim();
      const sortable = !!name && !columns.actions.includes(index) && th.dataset.sort !== 'off';
      th.classList.toggle('is-sortable', sortable);
      if (sortable && th.tabIndex !== 0) th.tabIndex = 0;
      const state = sort && sort.column === name ? (sort.direction === 'asc' ? 'ascending' : 'descending') : null;
      if (sortable && state) th.setAttribute('aria-sort', state); else th.removeAttribute('aria-sort');
    });
    const applySort = () => {
      if (!sort || onSort) return;
      const column = headings().findIndex(th => (th.textContent || '').trim() === sort.column);
      if (column >= 0) sortRows(element, column, sort.direction);
    };
    enhance(element);
    measureColumns();
    markSort();
    applySort();
    let frame = requestAnimationFrame(paginate);
    const observer = new MutationObserver(() => {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(() => {enhance(element);applySort();paginate();measureColumns();markSort();});
    });
    observer.observe(element, {childList: true, subtree: true, characterData: true});
    return () => {observer.disconnect();cancelAnimationFrame(frame);};
  });

  const pageCount = pageSize > 0 ? Math.max(1, Math.ceil(total / pageSize)) : 1;
  const current = Math.min(page, pageCount);
  const optional = columns.names.map((name, index) => ({name, index})).filter(({index}) => !columns.actions.includes(index));
  const defaults = optional.slice(0, MAX_DEFAULT_COLUMNS).map(({name}) => name);
  const visibleNames = (chosen ?? defaults).filter(name => columns.names.includes(name));
  const visible = new Set(optional.filter(({name}) => visibleNames.includes(name)).map(({index}) => index));
  const hidden = optional.filter(({index}) => !visible.has(index)).map(({index}) => index);
  const picker = optional.length > MAX_DEFAULT_COLUMNS;
  const choose = (next: string[] | null) => {
    setChosen(next);
    try {if (next) window.localStorage.setItem(storageKey, JSON.stringify(next)); else window.localStorage.removeItem(storageKey);} catch {/* preference unavailable */}
  };
  const scopeSelector = `[data-columns="${scope}"]`;
  /** Clicking (or pressing Enter on) a heading sorts by it; again reverses the order. */
  const sortBy = (target: EventTarget, key?: string) => {
    if (key && key !== 'Enter' && key !== ' ') return;
    const th = (target as Element).closest?.('th');
    if (!th || !th.classList.contains('is-sortable') || th.closest('table') !== table.current || th.parentElement?.parentElement?.tagName !== 'THEAD') return;
    const column = (th.textContent || '').trim();
    const next: TableSort = {column, direction: sort?.column === column && sort.direction === 'asc' ? 'desc' : 'asc'};
    if (onSort) onSort(next); else {setLocalSort(next); setPage(1);}
  };
  return <>
    {picker && <ColumnPicker label={label} options={optional} visible={visible} onChange={indices => choose(optional.filter(({index}) => indices.has(index)).map(({name}) => name))} onReset={() => choose(null)}/>}
    {picker && hidden.length > 0 && <style>{hidden.map(index => `${scopeSelector} > table > * > tr > :nth-child(${index + 1})`).join(',') + '{display:none}'}</style>}
    <div className={`table-scroll ui-data-table ${className}`} role="region" aria-label={label} tabIndex={0} data-columns={scope} onMouseOver={event => hover(event.target)} onMouseLeave={clearTip} onScroll={clearTip}><table ref={table} onClick={event => sortBy(event.target)} onKeyDown={event => {if (event.key === 'Enter' || event.key === ' ') {if ((event.target as Element).closest?.('th.is-sortable')) event.preventDefault(); sortBy(event.target, event.key);}}}>{children}</table></div>
    {tip && <div className="ui-cell-tooltip" role="tooltip" style={{left: tip.left, top: tip.top}}>{tip.text}</div>}
    {pageCount > 1 && <TablePager page={current} pageCount={pageCount} total={total} pageSize={pageSize} label={label} serverPaged={serverPaged} onPage={setPage}/>}
  </>;
}

/** Toolbar button listing the table's columns with show/hide checkboxes. */
function ColumnPicker({label, options, visible, onChange, onReset}: {label: string; options: {name: string; index: number}[]; visible: Set<number>; onChange: (visible: Set<number>) => void; onReset: () => void}) {
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const close = (event: MouseEvent | KeyboardEvent) => {
      if (event instanceof KeyboardEvent ? event.key === 'Escape' : !root.current?.contains(event.target as Node)) setOpen(false);
    };
    document.addEventListener('mousedown', close); document.addEventListener('keydown', close);
    return () => {document.removeEventListener('mousedown', close); document.removeEventListener('keydown', close);};
  }, [open]);
  const toggle = (index: number) => {
    const next = new Set(visible);
    if (next.has(index)) {if (next.size > 1) next.delete(index);} else next.add(index);
    onChange(next);
  };
  return <div className="ui-table-toolbar" ref={root}>
    <button type="button" className="ui-columns-button" aria-haspopup="true" aria-expanded={open} aria-label={`Choose columns for ${label}`} onClick={() => setOpen(!open)}>
      <Columns3 aria-hidden="true"/>Columns <span>{visible.size}/{options.length}</span>
    </button>
    {open && <div className="ui-columns-menu" role="group" aria-label={`${label} columns`}>
      <p>Show columns</p>
      <ul>{options.map(({name, index}) => <li key={index}><label><input type="checkbox" checked={visible.has(index)} disabled={visible.has(index) && visible.size === 1} onChange={() => toggle(index)}/>{name}</label></li>)}</ul>
      <footer><button type="button" className="button-text" onClick={() => onChange(new Set(options.map(({index}) => index)))}>Show all</button><button type="button" className="button-text" onClick={onReset}>Reset to default</button></footer>
    </div>}
  </div>;
}

/** Pager shown under a paged table: range, first/previous/next/last and page numbers. */
function TablePager({page, pageCount, total, pageSize, label, serverPaged, onPage}: {page: number; pageCount: number; total: number; pageSize: number; label: string; serverPaged: boolean; onPage: (page: number) => void}) {
  const first = (page - 1) * pageSize + 1, last = Math.min(total, page * pageSize);
  const numbers = [...new Set([1, page - 1, page, page + 1, pageCount])].filter(n => n >= 1 && n <= pageCount).sort((a, b) => a - b);
  return <nav className="ui-pagination ui-table-pager" aria-label={`${label} pages`}>
    <span>{serverPaged ? 'Rows' : 'Showing'} <strong>{first}–{last}</strong> of <strong>{total}</strong>{serverPaged ? ' on this page' : ''}</span>
    <div>
      <button type="button" className="ui-pager-button" disabled={page <= 1} onClick={() => onPage(1)} aria-label="First page"><ChevronsLeft aria-hidden="true"/></button>
      <button type="button" className="ui-pager-button" disabled={page <= 1} onClick={() => onPage(page - 1)} aria-label="Previous page"><ChevronLeft aria-hidden="true"/></button>
      {numbers.map((number, index) => <span key={number} className="ui-pager-numbers">
        {index > 0 && number - numbers[index - 1] > 1 && <span className="ui-pager-gap" aria-hidden="true">…</span>}
        <button type="button" className={`ui-pager-button${number === page ? ' is-current' : ''}`} aria-current={number === page ? 'page' : undefined} aria-label={`Page ${number}`} onClick={() => onPage(number)}>{number}</button>
      </span>)}
      <button type="button" className="ui-pager-button" disabled={page >= pageCount} onClick={() => onPage(page + 1)} aria-label="Next page"><ChevronRight aria-hidden="true"/></button>
      <button type="button" className="ui-pager-button" disabled={page >= pageCount} onClick={() => onPage(pageCount)} aria-label="Last page"><ChevronsRight aria-hidden="true"/></button>
    </div>
  </nav>;
}

export function EmptyState({children = 'No matching records.'}: {children?: ReactNode}) {
  return <div className="ui-empty-state"><Inbox aria-hidden="true"/><p className="ui-empty-text">{children}</p></div>;
}

/** Previous/next pager for lists paged by the server or by the caller. */
export function Pagination({page, pageCount, total, onPage, label = 'records'}: {page: number; pageCount: number; total?: number; onPage: (page: number) => void; label?: string}) {
  if (pageCount <= 1) return null;
  return <nav className="ui-pagination" aria-label={`${label} pages`}>
    <span>Page {page} of {pageCount}{total !== undefined ? ` · ${total.toLocaleString('en-IN')} ${label}` : ''}</span>
    <div>
      <button type="button" className="button-secondary button-sm" disabled={page <= 1} onClick={() => onPage(page - 1)} aria-label="Previous page"><ChevronLeft className="button-icon"/>Previous</button>
      <button type="button" className="button-secondary button-sm" disabled={page >= pageCount} onClick={() => onPage(page + 1)} aria-label="Next page">Next<ChevronRight className="button-icon"/></button>
    </div>
  </nav>;
}

export function RecordTable({headings, rows, label = 'Records', pageSize = TABLE_PAGE_SIZE}: {headings: string[]; rows: ReactNode[][]; label?: string; pageSize?: number}) {
  return <><DataTable label={label} pageSize={pageSize}><thead><tr>{headings.map((heading, index) => <th key={index} scope="col">{heading}</th>)}</tr></thead><tbody>{rows.map((row, index) => <tr key={index}>{row.map((cell, column) => <td key={column}>{cell}</td>)}</tr>)}</tbody></DataTable>
    {!rows.length && <EmptyState/>}</>;
}
