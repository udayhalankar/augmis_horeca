import { View, Text } from "react-native";
import type { Schema } from "@nexahoreca/api-client";
import { CRMFields } from "./crm-fields";
import { Button, styles } from "./ui";
export function SalesFields({ schema, values, onChange, disabled, existing }: { schema: Schema; values: Record<string, unknown>; onChange: (v: Record<string, unknown>) => void; disabled?: boolean; existing?: boolean }) {
  const properties = { ...schema.properties }; delete properties.lines;
  if (existing) for (const key of ["customer_id", "source", "source_reference"]) if (properties[key]) properties[key] = { ...properties[key], readOnly: true };
  const lineSchema: Schema = { properties: { product_id: { reference: "products", label: "Product" }, quantity: { type: "string", label: "Quantity" }, uom_id: { reference: "uoms", label: "Sales UOM (blank uses product default)" }, salesperson_discount: { type: "string", label: "Salesperson discount %" } } };
  const lines = (values.lines || []) as Record<string, unknown>[];
  return <View style={{ gap: 20 }}><CRMFields schema={{ ...schema, properties }} values={values} onChange={(next) => { if (next.customer_id !== values.customer_id) next = { ...next, executive_id: null, opportunity_id: null, payment_term_id: null, delivery_address_id: null }; if (next.delivery_method === "pickup") next = { ...next, delivery_address_id: null, delivery_charge: "0", delivery_tax_code_id: null }; onChange(next); }} disabled={disabled} />{lines.map((line, index) => <View key={index} style={styles.card}><Text style={styles.heading}>Item {index+1}</Text><CRMFields schema={lineSchema} values={line} onChange={(next) => onChange({ ...values, lines: lines.map((row, i) => i === index ? next : row) })} disabled={disabled} /><Button title="Remove item" secondary disabled={disabled || lines.length === 1} onPress={() => onChange({ ...values, lines: lines.filter((_, i) => i !== index) })} /></View>)}<Button title="Add item" secondary disabled={disabled || lines.length >= 100} onPress={() => onChange({ ...values, lines: [...lines, { product_id: "", quantity: "1", uom_id: null, salesperson_discount: "0" }] })} /></View>;
}
