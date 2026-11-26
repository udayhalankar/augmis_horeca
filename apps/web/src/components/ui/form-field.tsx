"use client";
import {cloneElement,useId,type ReactElement} from 'react';
import {FieldLabel} from './form';

/** Labeled native control, with the label and required marker outside its content. */
export function FormField({label,required=false,children}:{label:string;required?:boolean;children:ReactElement<{id?:string;'aria-label'?:string}>}){
 const id=useId();
 return <div className="form-field"><FieldLabel htmlFor={id} required={required}>{label}</FieldLabel>{cloneElement(children,{id,'aria-label':label})}</div>;
}
