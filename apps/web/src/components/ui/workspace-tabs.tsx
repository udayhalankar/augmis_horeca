"use client";

import {useId, useRef, type ReactNode, type KeyboardEvent} from 'react';

export type WorkspaceTab<Key extends string = string> = {key: Key; label: string; disabled?: boolean};

/** Controlled tabs: selection stays with the owning workflow; keyboard focus follows selection. */
export function WorkspaceTabs<Key extends string>({label, items, value, onChange, disabled = false, children}: {
  label: string; items: WorkspaceTab<Key>[]; value: Key; onChange: (key: Key) => void;
  disabled?: boolean; children: ReactNode;
}) {
  const id = useId();
  const buttons = useRef(new Map<string, HTMLButtonElement>());
  const enabled = items.filter(item => !disabled && !item.disabled);
  const tabId = (key: string) => `${id}-tab-${key}`;
  function keyDown(event: KeyboardEvent<HTMLButtonElement>, key: string) {
    if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key) || !enabled.length) return;
    event.preventDefault();
    const index = enabled.findIndex(item => item.key === key);
    const next = event.key === 'Home' ? 0 : event.key === 'End' ? enabled.length - 1
      : (index + (event.key === 'ArrowRight' ? 1 : -1) + enabled.length) % enabled.length;
    const item = enabled[next];
    buttons.current.get(item.key)?.focus();
    onChange(item.key);
  }
  return <div className="ui-tabs">
    <nav aria-label={label} className="ui-tabs-navigation">
      <div role="tablist" aria-label={label} className="ui-tab-list">
        {items.map(item => <button key={item.key} type="button" role="tab"
          id={tabId(item.key)} aria-selected={item.key === value} aria-controls={`${id}-panel`}
          tabIndex={item.key === value ? 0 : -1} disabled={disabled || item.disabled}
          className="ui-tab" ref={node => {if(node) buttons.current.set(item.key, node); else buttons.current.delete(item.key);}}
          onClick={() => onChange(item.key)} onKeyDown={event => keyDown(event, item.key)}>{item.label}</button>)}
      </div>
    </nav>
    <div role="tabpanel" id={`${id}-panel`} aria-labelledby={tabId(value)} tabIndex={0} className="ui-tab-panel">{children}</div>
  </div>;
}
