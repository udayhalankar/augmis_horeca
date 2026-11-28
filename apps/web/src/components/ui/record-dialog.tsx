"use client";

import {useEffect, useId, useRef, type ReactNode} from 'react';
import {X} from 'lucide-react';
import {Button} from './form';
import {formatValueCell} from './data-table';

/** Native modal supplies focus containment, an inert background and Escape handling. */
export function RecordDialog({title, children, onClose, busy = false, feedback, inline = false, appearance = 'default'}: {
  title: string; children: ReactNode; onClose: () => void; busy?: boolean; feedback?: ReactNode; inline?: boolean; appearance?: 'default'|'form';
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const heading = useId();
  const content = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const element = content.current;
    if (!element) return;
    // Record fields (<dt>label</dt><dd>value</dd>) get the same readable values as tables.
    const format = () => element.querySelectorAll<HTMLElement>('dd').forEach(value => {
      const term = value.previousElementSibling?.tagName === 'DT' ? value.previousElementSibling : value.parentElement?.querySelector(':scope > dt');
      formatValueCell(value, term?.textContent || '');
    });
    format();
    let frame = 0;
    const observer = new MutationObserver(() => {cancelAnimationFrame(frame);frame = requestAnimationFrame(format);});
    observer.observe(element, {childList: true, subtree: true, characterData: true});
    return () => {observer.disconnect();cancelAnimationFrame(frame);};
  });
  useEffect(() => {
    if (inline) return;
    const element = dialog.current;
    if (!element) return;
    const trigger = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    const overflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    element.showModal();
    return () => {
      element.close();
      document.body.style.overflow = overflow;
      if (trigger?.isConnected) trigger.focus();
    };
  }, [inline]);
  if (inline) return <>{children}</>;
  return <dialog ref={dialog} aria-labelledby={heading} className={`ui-record-dialog${appearance==='form'?' ui-form-dialog':''}`}
    onCancel={event => {event.preventDefault();if (!busy) onClose();}}>
    <header className="ui-dialog-heading"><h2 id={heading}>{title}</h2><Button variant="text" disabled={busy} onClick={onClose} aria-label="Close dialog" icon={false}><X aria-hidden="true"/></Button></header>
    <div className="ui-dialog-content" aria-busy={busy} ref={content}>{feedback}<fieldset className="ui-dialog-fields" disabled={busy}>{children}</fieldset></div>
  </dialog>;
}
