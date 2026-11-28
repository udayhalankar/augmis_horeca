import {NativeLocationPicker} from './location-picker';
import { Text, TextInput, View } from "react-native";
import type { Schema } from "@nexahoreca/api-client";
import {NativeReferenceInput} from "./reference-input";
import { Button, styles } from "./ui";

export function CRMChoice({resource,value,onChange,label,disabled}:{resource:string;value:unknown;onChange:(id:string|null)=>void;label:string;disabled?:boolean}){
 return <NativeReferenceInput resource={resource} value={value} onChange={v=>onChange(v as string|null)} label={label} disabled={disabled}/>;
}

function resolved(schema: Schema, root: Schema): Schema {
  if (schema.$ref) return resolved(root.$defs?.[schema.$ref.split("/").at(-1)!] || {}, root);
  if (schema.anyOf) return { ...resolved(schema.anyOf.find((s) => s.type !== "null") || {}, root), ...schema, anyOf: undefined };
  return schema;
}
export function initialCRMValues(schema: Schema, today: string) {
  return Object.fromEntries(Object.entries(schema.properties || {}).filter(([key]) => key !== "version" && !(schema.properties?.location_id?.location_picker && ["latitude","longitude"].includes(key))).map(([key, property]) => {
    const field = resolved(property, schema);
    return [key, ["work_date", "expense_date", "starts_on", "ends_on"].includes(key) ? today : field.default !== undefined ? field.default : property.anyOf?.some((s) => s.type === "null") ? null : field.type === "integer" || field.type === "number" ? "0" : ""];
  }));
}
export function CRMFields({ schema, values, onChange, disabled }: { schema: Schema; values: Record<string, unknown>; onChange: (values: Record<string, unknown>) => void; disabled?: boolean }) {
  return <View style={{ gap: 18 }}>{Object.entries(schema.properties || {}).filter(([key]) => key !== "version" && !(schema.properties?.location_id?.location_picker && ["latitude","longitude"].includes(key))).map(([key, property]) => {
    const field = resolved(property, schema); const label = field.label || key.replace(/_id$/, "").replaceAll("_", " ");
    const set = (value: unknown) => onChange({ ...values, [key]: value });
    if (field.location_picker) return <NativeLocationPicker key={key} label={label} value={values[key]} onChange={set} disabled={disabled} onSelected={selection=>onChange({...values,[key]:selection.id,...(schema.properties?.address?.type==='string'?{address:selection.address}:{})})}/>;
    if (field.reference) return <CRMChoice key={key} resource={field.reference === "sales-addresses" ? `sales-addresses?customer_id=${encodeURIComponent(String(values.customer_id || ""))}` : field.reference} label={label} value={values[key]} onChange={set} disabled={disabled || field.readOnly} />;
    if (field.type === "boolean") return <View key={key}><Text style={styles.label}>{label}</Text><Button title={values[key] ? "Enabled" : "Disabled"} secondary={!values[key]} disabled={disabled || field.readOnly} onPress={() => set(!values[key])} /></View>;
    if (field.enum) return <View key={key} style={{ gap: 6 }}><Text style={styles.label}>{label}</Text><View style={styles.row}>{field.enum.map((option) => <Button key={option} title={option.replaceAll("_", " ")} secondary={values[key] !== option} disabled={disabled || field.readOnly} onPress={() => set(option)} />)}</View></View>;
    const numeric = field.type === "integer" || field.type === "number" || ["monthly_potential", "expected_value", "quantity", "amount", "sales_target", "collection_target"].includes(key);
    return <View key={key} style={{ gap: 6 }}><Text style={styles.label}>{label}{field.format === "date" ? " (YYYY-MM-DD)" : ""}</Text><TextInput accessibilityLabel={label} style={styles.input} editable={!disabled && !field.readOnly} value={values[key] == null ? "" : String(values[key])} multiline={["notes", "description", "address"].includes(key)} keyboardType={numeric ? "decimal-pad" : "default"} autoCapitalize={key === "email" ? "none" : "sentences"} maxLength={field.maxLength || 5000} onChangeText={(value) => set(value === "" && property.anyOf?.some((s) => s.type === "null") ? null : value)} /></View>;
  })}</View>;
}




