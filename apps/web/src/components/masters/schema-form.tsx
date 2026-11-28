"use client";

import {LocationPicker} from '@/components/ui/location-picker';
import { useId } from "react";
import type { LocationSelection,Schema } from "@nexahoreca/api-client";
import {ReferenceInput} from '@/components/ui/reference-input';
import {FieldLabel} from '@/components/ui/form';
import {Plus, Trash2} from 'lucide-react';

export function title(key: string) {
  const labels: Record<string, string> = { code: "Code / SKU", name: "Name", uom_id: "Base UOM", purchase_uom_id: "Purchase UOM", sales_uom_id: "Sales UOM", hsn_sac: "HSN / SAC", gst_rate: "GST %", gstin: "GSTIN", pan: "PAN", ifsc: "IFSC", conversion_factor: "Base units per purchase unit", sales_conversion_factor: "Base units per sales unit", minimum_margin: "Minimum margin %", supplied_category_ids: "Supplied categories", is_active: "Active", role_ids: "Assigned roles" };
  return labels[key] || key.replace(/_ids?$/, "").replaceAll("_", " ").replace(/^./, (c) => c.toUpperCase());
}

function singular(label: string) {
  if (/addresses$/i.test(label)) return label.replace(/addresses$/i, "address");
  return label.replace(/ies$/i, "y").replace(/s$/, "");
}

function resolve(schema: Schema, root: Schema): Schema {
  if (schema.$ref) return resolve(root.$defs?.[schema.$ref.split("/").at(-1)!] || {}, root);
  if (schema.anyOf) return { ...resolve(schema.anyOf.find((s) => s.type !== "null") || {}, root), ...schema, anyOf: undefined };
  return schema;
}

export function defaults(schema: Schema, root = schema): unknown {
  const field = resolve(schema, root);
  if (field.default !== undefined) return field.default;
  if (field.enum?.length) return field.enum[0];
  if (field.type === "object" || field.properties) return Object.fromEntries(Object.entries(field.properties || {}).filter(([key]) => key !== "version").map(([key, s]) => [key, defaults(s, root)]));
  if (field.type === "array") return [];
  if (field.type === "boolean") return false;
  if (schema.anyOf?.some((s) => s.type === "null")) return null;
  return field.type === "integer" || field.type === "number" ? 0 : "";
}


function FieldEditor({ fieldKey, schema, root, value, onChange, disabled, editing, required,onLocationSelected, asItem = false }: {
  fieldKey: string; schema: Schema; root: Schema; value: unknown; onChange: (value: unknown) => void; disabled?: boolean; editing?: boolean; required?: boolean;onLocationSelected?:(selection:LocationSelection)=>void;
  /** Rendered as one entry of a repeating list: the group keeps its name for assistive technology, the list shows the number. */
  asItem?: boolean;
}) {
  const id = useId();
  const field = resolve(schema, root);
  const label = field.label || title(fieldKey);
  const nullable = schema.anyOf?.some((s) => s.type === "null");
  if (field.location_picker) return <LocationPicker value={value} onChange={onChange} disabled={disabled} label={label} onSelected={onLocationSelected}/>;
  if (field.reference) return <div className="form-field"><FieldLabel htmlFor={id} required={required && !nullable}>{label}</FieldLabel><ReferenceInput inputId={id} resource={field.reference} value={value} onChange={onChange} multiple={field.multiple} disabled={disabled} label={label} required={required && !nullable} /></div>;
  if ((field.type === "object" || field.properties) && asItem) return <fieldset className="ui-item-object"><legend className="sr-only">{label}</legend><SchemaFields schema={field} root={root} value={(value || {}) as Record<string, unknown>} onChange={onChange} disabled={disabled} /></fieldset>;
  if (field.type === "object" || field.properties) return <fieldset className="form-section wide"><legend>{label}</legend><SchemaFields schema={field} root={root} value={(value || {}) as Record<string, unknown>} onChange={onChange} disabled={disabled} /></fieldset>;
  if (field.type === "array") {
    const rows = (Array.isArray(value) ? value : []) as unknown[];
    const item = field.items || { type: "string" };
    const noun = singular(label.toLowerCase());
    const add = () => onChange([...rows, defaults(item, root)]);
    return <fieldset className="ui-items wide"><legend className="sr-only">{label}</legend>
      <div className="ui-items-head"><span className="ui-items-title">{label}</span><span className="ui-items-count">{rows.length}</span>
        {!disabled && <button type="button" className="button-secondary button-sm" onClick={add}><Plus className="button-icon" aria-hidden="true"/>Add {noun}</button>}</div>
      {rows.length ? <ol className="ui-items-list">{rows.map((row, index) => <li key={String((row as Record<string, unknown>)?.id || index)} className="ui-item">
        <span className="ui-item-index" aria-hidden="true">{index + 1}</span>
        <div className="ui-item-fields"><FieldEditor fieldKey={`${label} ${index + 1}`} schema={item} root={root} value={row} onChange={(v) => onChange(rows.map((r, i) => i === index ? v : r))} disabled={disabled} asItem /></div>
        {!disabled && <button type="button" className="ui-item-remove" aria-label={`Remove ${noun}`} title={`Remove ${noun}`} onClick={() => onChange(rows.filter((_, i) => i !== index))}><Trash2 aria-hidden="true"/></button>}
      </li>)}</ol>
      : <p className="ui-items-empty">No {label.toLowerCase()} added yet.</p>}
    </fieldset>;
  }
  if (field.type === "boolean") return <div className="form-field checkbox-field"><label htmlFor={id}><input id={id} type="checkbox" checked={Boolean(value)} disabled={disabled} onChange={(e) => onChange(e.target.checked)} /><span className="ui-label-text">{label}</span></label></div>;
  const number = field.type === "integer" || field.type === "number";
  const password = fieldKey === "password" || fieldKey === "bank_account";
  return <div className={`form-field ${fieldKey === "description" ? "wide" : ""}`}>
    <FieldLabel htmlFor={id} required={required && !nullable}>{label}</FieldLabel>
    {field.enum ? <select id={id} aria-label={label} required={required && !nullable} value={String(value ?? "")} disabled={disabled} onChange={(e) => onChange(e.target.value)}>{field.enum.map((item) => <option value={item} key={item}>{title(item)}</option>)}</select> : fieldKey === "description" ? <textarea id={id} aria-label={label} required={required && !nullable} rows={3} value={String(value ?? "")} maxLength={field.maxLength} disabled={disabled} onChange={(e) => onChange(e.target.value)} /> : <input id={id} aria-label={label} type={password ? "password" : field.format === "date" ? "date" : field.format === "email" ? "email" : number ? "number" : "text"} step={field.type === "integer" ? 1 : "any"} min={field.minimum} max={field.maximum} minLength={field.minLength} maxLength={field.maxLength} autoComplete={password ? "new-password" : undefined} value={String(value ?? "")} required={required && !nullable} disabled={disabled || (fieldKey === "code" && editing)} onChange={(e) => onChange(e.target.value === "" && nullable ? null : field.type === "integer" ? Number(e.target.value) : e.target.value)} />}
    {field.description && <small>{field.description}</small>}
  </div>;
}

export function SchemaFields({ schema, root = schema, value, onChange, disabled, editing, canEditBank = true }: {
  schema: Schema; root?: Schema; value: Record<string, unknown>; onChange: (value: Record<string, unknown>) => void; disabled?: boolean; editing?: boolean; canEditBank?: boolean;
}) {
  return <div className="form-grid">{Object.entries(schema.properties || {}).filter(([key]) => !["id", "version"].includes(key) && !(schema.properties?.location_id?.location_picker && ["latitude","longitude"].includes(key))).map(([key, field]) => <FieldEditor key={key} fieldKey={key} schema={field.reference === "sales-addresses" ? { ...field, reference: `sales-addresses?customer_id=${encodeURIComponent(String(value.customer_id || ""))}` } : field} root={root} value={value[key]} onChange={(next) => onChange({ ...value, [key]: next })} onLocationSelected={selection=>onChange({...value,[key]:selection.id,...(schema.properties?.line1?{...Object.fromEntries(['line1','line2','city','state','postal_code','country'].map(k=>[k,selection.address_parts?.[k]||''])),line1:selection.address_parts?.line1||selection.address.slice(0,200)}:schema.properties?.address?.type==='string'?{address:selection.address}:{})})} disabled={disabled || field.readOnly || (field.bank && !canEditBank)} editing={editing} required={schema.required?.includes(key)} />)}</div>;
}



