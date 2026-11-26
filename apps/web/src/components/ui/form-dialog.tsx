'use client';
import type {ComponentProps,FormEvent,ReactNode} from 'react';
import {RecordDialog} from './record-dialog';
import {Button} from './form';
import './form-dialog.css';

/** Opt-in form shell. Owns presentation; the caller keeps validation and saving. */
export function FormDialog({title,children,onClose,onSubmit,busy=false,feedback,canSubmit=true,submitLabel='Save',cancelLabel='Cancel'}:{
 title:string;children:ReactNode;onClose:()=>void;onSubmit:(event:FormEvent<HTMLFormElement>)=>void;busy?:boolean;feedback?:ReactNode;canSubmit?:boolean;submitLabel?:string;cancelLabel?:string;
}){
 return <FormDialogFrame title={title} onClose={onClose} busy={busy}><DialogForm onSubmit={onSubmit} footer={<><Button variant="secondary" disabled={busy} onClick={onClose}>{cancelLabel}</Button>{canSubmit&&<Button type="submit" disabled={busy}>{busy?'Saving…':submitLabel}</Button>}</>}>{feedback}{children}</DialogForm></FormDialogFrame>;
}

/** Pair related fields on desktop and stack them on narrow screens. */
export function FormRow({children}:{children:ReactNode}){return <div className="ui-form-dialog-row">{children}</div>;}

/** Adopt the shared shell without replacing a workflow's existing form or actions.
 * Mixed detail/editor dialogs opt in only while editing. Inline settings stay inline.
 */
export function FormDialogFrame({children,feedback,formAppearance=true,...props}:
 Omit<ComponentProps<typeof RecordDialog>,'appearance'> & {formAppearance?:boolean}){
 return <RecordDialog {...props} appearance={formAppearance?'form':'default'} feedback={feedback&&formAppearance?<div className="ui-form-dialog-feedback">{feedback}</div>:feedback}>{children}</RecordDialog>;
}

/** Keep native form submission, validation and workflow-specific footer actions intact. */
export function DialogForm({children,footer,className='',...props}:ComponentProps<'form'> & {footer:ReactNode}){
 return <form {...props} className={`ui-form-dialog-form ${className}`}><div className="ui-form-dialog-body">{children}</div><footer className="ui-form-dialog-footer">{footer}</footer></form>;
}
