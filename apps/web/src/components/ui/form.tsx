import type {ComponentProps, ReactNode} from 'react';

export function FieldLabel({children, required, ...props}: ComponentProps<'label'> & {required?: boolean}) {
  return <label {...props} className={`ui-field-label ${props.className || ''}`}><span className="ui-label-text">{children}{required && <span className="ui-required" aria-hidden="true"> *</span>}</span></label>;
}

export function FormActions({children}: {children: ReactNode}) {
  return <div className="form-actions ui-form-actions">{children}</div>;
}

/** Checkbox labels remain inline and use the shared form spacing. */
export function CheckboxField({label,...props}: Omit<ComponentProps<'input'>,'type'> & {label:string}) {
  return <div className="form-field checkbox-field"><label><input {...props} type="checkbox"/><span className="ui-label-text">{label}</span></label></div>;
}

export function Button({variant = 'primary', className = '', type = 'button', ...props}: ComponentProps<'button'> & {variant?: 'primary' | 'secondary' | 'text'}) {
  return <button {...props} type={type} className={`button-${variant} ${className}`}/>;
}
