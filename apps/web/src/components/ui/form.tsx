import {createElement, type ComponentProps, type ReactNode} from 'react';
import {Ban, Check, Copy, Download, Eye, FileText, Pause, Pencil, Play, Plus, Printer, RefreshCw, RotateCcw, Save, Search, Send, Trash2, Upload, X, type LucideIcon} from 'lucide-react';

export function FieldLabel({children, required, ...props}: ComponentProps<'label'> & {required?: boolean}) {
  return <label {...props} className={`ui-field-label ${props.className || ''}`}><span className="ui-label-text">{children}{required && <span className="ui-required" aria-hidden="true"> *</span>}</span></label>;
}

export function FormActions({children}: {children: ReactNode}) {
  return <div className="form-actions ui-form-actions">{children}</div>;
}

/** Group related fields under a small heading. Fields pair up in two columns. */
export function FormSection({title, icon: Icon, children}: {title: string; icon?: LucideIcon; children: ReactNode}) {
  return <fieldset className="ui-form-section"><legend>{Icon && <Icon aria-hidden="true"/>}{title}</legend>{children}</fieldset>;
}

/** Checkbox labels remain inline and use the shared form spacing. */
export function CheckboxField({label,...props}: Omit<ComponentProps<'input'>,'type'> & {label:string}) {
  return <div className="form-field checkbox-field"><label><input {...props} type="checkbox"/><span className="ui-label-text">{label}</span></label></div>;
}

/** Leading verb → icon. Keeps every action across the app visually consistent without per-screen work. */
const VERB_ICONS: [RegExp, LucideIcon][] = [
  [/^refresh|^reload|^retry/i, RefreshCw],
  [/^(new|create|add)\b/i, Plus],
  [/^(export|download)\b/i, Download],
  [/^(import|upload)\b/i, Upload],
  [/^print\b/i, Printer],
  [/^(edit|change|update|rename)\b/i, Pencil],
  [/^(delete|remove)\b/i, Trash2],
  [/^(approve|accept|confirm|verify|complete|mark .* (complete|done|paid|received))\b/i, Check],
  [/^(reject|decline)\b/i, X],
  [/^(cancel|void)\b(?! form| changes| preview)/i, Ban],
  [/^(view|open|show|review)\b/i, Eye],
  [/^(send|submit|publish|invite|notify|request)\b/i, Send],
  [/^save\b/i, Save],
  [/^(search|find|look up)\b/i, Search],
  [/^(pause|suspend|hold)\b/i, Pause],
  [/^(start|resume|activate|run)\b/i, Play],
  [/^(duplicate|copy|clone)\b/i, Copy],
  [/^(reset|restore|undo|revert)\b/i, RotateCcw],
  [/^(generate|draft)\b/i, FileText],
];

function iconFor(children: ReactNode): LucideIcon | null {
  if (typeof children !== 'string') return null;
  const text = children.trim();
  if (text.startsWith('+')) return null;
  return VERB_ICONS.find(([pattern]) => pattern.test(text))?.[1] ?? null;
}

function buttonIcon(icon: LucideIcon | false | undefined, variant: string, children: ReactNode) {
  const glyph = icon === false ? null : icon ?? (variant === 'text' ? null : iconFor(children));
  return glyph ? createElement(glyph, {className: 'button-icon', 'aria-hidden': true}) : null;
}

export function Button({variant = 'primary', size = 'md', icon, className = '', type = 'button', children, ...props}: ComponentProps<'button'> & {
  variant?: 'primary' | 'secondary' | 'text' | 'danger'; size?: 'sm' | 'md';
  /** An explicit icon, or `false` to suppress the automatic one. */
  icon?: LucideIcon | false;
}) {
  return <button {...props} type={type} className={`button-${variant}${size === 'sm' ? ' button-sm' : ''} ${className}`}>{buttonIcon(icon, variant, children)}{children}</button>;
}
