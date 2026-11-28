import { Text, View } from 'react-native';
import type { Schema } from '@nexahoreca/api-client';
import { CRMFields, initialCRMValues } from './crm-fields';
import {NativeReferenceInput} from './reference-input';
import { Button, styles } from './ui';

function resolve(field:Schema,root:Schema):Schema {
  if(field.$ref) return resolve(root.$defs?.[field.$ref.split('/').at(-1)!] || {},root);
  if(field.anyOf) return {...resolve(field.anyOf.find(f=>f.type !== 'null') || {},root),...field,anyOf:undefined};
  return field;
}
export function wmsDefaults(schema:Schema,root=schema):Record<string,unknown> {
  return Object.fromEntries(Object.entries(schema.properties || {}).filter(([key])=>!(schema.properties?.location_id?.location_picker&&["latitude","longitude"].includes(key))).map(([key,value])=>{const field=resolve(value,root);return [key,field.type === 'array' ? [] : (field.properties ? wmsDefaults(field,root) : field.default!==undefined?field.default:field.enum?.[0]??initialCRMValues({properties:{[key]:field}},'')[key])];}));
}
export function WmsFields({schema,root=schema,values,onChange,disabled}: {schema:Schema;root?:Schema;values:Record<string,unknown>;onChange:(v:Record<string,unknown>)=>void;disabled?:boolean}) {
  return <View style={{gap:18}}>{Object.entries(schema.properties || {}).filter(([key])=>!(schema.properties?.location_id?.location_picker&&["latitude","longitude"].includes(key))).map(([key,value])=>{
    const field=resolve(value,root); const label=key.replaceAll('_',' '); const set=(next:unknown)=>onChange({...values,[key]:next});
    if(field.reference&&field.multiple)return <NativeReferenceInput key={key} resource={field.reference} label={label} value={values[key]} onChange={set} multiple disabled={disabled}/>;
    if(field.type === 'array') {
      const items=(values[key] || []) as Record<string,unknown>[]; const item=resolve(field.items || {},root);
      return <View key={key} style={styles.card}><Text style={styles.heading}>{label}</Text>{items.map((row,i)=><View key={i} style={{gap:12}}><Text>{label} {i+1}</Text><WmsFields schema={item} root={root} values={row} onChange={v=>set(items.map((old,j)=>i === j ? v : old))} disabled={disabled} />{!disabled && <Button secondary title={`Remove line ${i+1}`} onPress={()=>set(items.filter((_,j)=>j !== i))} />}</View>)}{!disabled && <Button secondary title={`Add ${label}`} onPress={()=>set([...items,wmsDefaults(item,root)])} />}</View>;
    }
    return <CRMFields key={key} schema={{properties:{[key]:field},$defs:root.$defs}} values={values} onChange={onChange} disabled={disabled} />;
  })}</View>;
}
