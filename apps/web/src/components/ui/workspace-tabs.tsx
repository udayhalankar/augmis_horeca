"use client";

import {Fragment, useCallback, useEffect, useId, useRef, useState, type ReactNode, type KeyboardEvent} from 'react';
import {ChevronLeft, ChevronRight} from 'lucide-react';

export type WorkspaceTab<Key extends string = string> = {key: Key; label: string; disabled?: boolean; group?: string};

/** Controlled tabs: selection stays with the owning workflow; keyboard focus follows selection.
 * Tabs never wrap onto a second line. Large grouped sets ("rail") list every section,
 * grouped, in a compact side column; smaller sets scroll horizontally with arrows. */
export function WorkspaceTabs<Key extends string>({label, items, value, onChange, disabled = false, children, layout = 'auto'}: {
  label: string; items: WorkspaceTab<Key>[]; value: Key; onChange: (key: Key) => void;
  disabled?: boolean; children: ReactNode; layout?: 'auto' | 'bar' | 'rail';
}) {
  const id = useId();
  const buttons = useRef(new Map<string, HTMLButtonElement>());
  const list = useRef<HTMLDivElement>(null);
  const [overflow, setOverflow] = useState({start: false, end: false});
  const grouped = items.some(item => item.group);
  const rail = layout === 'rail' || (layout === 'auto' && grouped && items.length > 8);
  const vertical = rail;
  const enabled = items.filter(item => !disabled && !item.disabled);
  const tabId = (key: string) => `${id}-tab-${key}`;

  const measure = useCallback(() => {
    const element = list.current;
    if (!element) return;
    const start = element.scrollLeft > 2;
    const end = element.scrollLeft + element.clientWidth < element.scrollWidth - 2;
    setOverflow(previous => previous.start === start && previous.end === end ? previous : {start, end});
  }, []);
  useEffect(() => {
    const element = list.current;
    if (!element) return;
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(element);
    element.addEventListener('scroll', measure, {passive: true});
    return () => {observer.disconnect();element.removeEventListener('scroll', measure);};
  }, [measure, items.length]);
  useEffect(() => {
    const selected = buttons.current.get(value);
    const element = list.current;
    if (!selected || !element || element.scrollWidth <= element.clientWidth) return;
    const left = selected.offsetLeft - element.offsetLeft;
    if (left < element.scrollLeft || left + selected.offsetWidth > element.scrollLeft + element.clientWidth) element.scrollLeft = left - 40;
  }, [value]);

  function keyDown(event: KeyboardEvent<HTMLButtonElement>, key: string) {
    const back = vertical ? ['ArrowUp', 'ArrowLeft'] : ['ArrowLeft'];
    const forward = vertical ? ['ArrowDown', 'ArrowRight'] : ['ArrowRight'];
    if (![...back, ...forward, 'Home', 'End'].includes(event.key) || !enabled.length) return;
    event.preventDefault();
    const index = enabled.findIndex(item => item.key === key);
    const next = event.key === 'Home' ? 0 : event.key === 'End' ? enabled.length - 1
      : (index + (forward.includes(event.key) ? 1 : -1) + enabled.length) % enabled.length;
    const item = enabled[next];
    buttons.current.get(item.key)?.focus();
    onChange(item.key);
  }
  const scrollBy = (direction: 1 | -1) => list.current?.scrollBy({left: direction * Math.max(160, (list.current?.clientWidth || 0) * .6)});

  return <div className={`ui-tabs${rail ? ' is-rail' : ''}`}>
    <nav aria-label={label} className="ui-tabs-navigation">
      {overflow.start && <button type="button" className="ui-tab-scroll is-start" tabIndex={-1} aria-hidden="true" onClick={() => scrollBy(-1)}><ChevronLeft/></button>}
      <div role="tablist" aria-label={label} aria-orientation={vertical ? 'vertical' : 'horizontal'} className="ui-tab-list" ref={list}>
        {items.map((item, index) => {
          const groupStart = grouped && item.group && item.group !== items[index - 1]?.group;
          return <Fragment key={item.key}>
            {groupStart && (rail ? <p className="ui-tab-group-label" aria-hidden="true">{item.group}</p> : index > 0 && <span className="ui-tab-group-sep" aria-hidden="true"/>)}
            <button type="button" role="tab"
              id={tabId(item.key)} aria-selected={item.key === value} aria-controls={`${id}-panel`}
              tabIndex={item.key === value ? 0 : -1} disabled={disabled || item.disabled}
              className="ui-tab" ref={node => {if (node) buttons.current.set(item.key, node); else buttons.current.delete(item.key);}}
              onClick={() => onChange(item.key)} onKeyDown={event => keyDown(event, item.key)}>{item.label}</button>
          </Fragment>;
        })}
      </div>
      {overflow.end && <button type="button" className="ui-tab-scroll is-end" tabIndex={-1} aria-hidden="true" onClick={() => scrollBy(1)}><ChevronRight/></button>}
    </nav>
    <div role="tabpanel" id={`${id}-panel`} aria-labelledby={tabId(value)} tabIndex={0} className="ui-tab-panel">{children}</div>
  </div>;
}
