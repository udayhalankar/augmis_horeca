import {Text,TextInput,View} from 'react-native';
import {styles} from './ui';
export type DueDateValue={date:string;time:string};
export function dueInstant(value:DueDateValue){
 const match=/^(\d{2})\/(\d{2})\/(\d{4})$/.exec(value.date);const clock=/^(\d{2}):(\d{2})$/.exec(value.time);
 if(!match||!clock)throw new Error('Enter the due date as DD/MM/YYYY and time as HH:MM.');
 const [,day,month,year]=match;const [,hour,minute]=clock;
 const date=new Date(Number(year),Number(month)-1,Number(day),Number(hour),Number(minute));
 if(date.getFullYear()!==Number(year)||date.getMonth()!==Number(month)-1||date.getDate()!==Number(day)||date.getHours()!==Number(hour)||date.getMinutes()!==Number(minute))throw new Error('Enter a valid due date and time.');
 return date.toISOString();
}
export function DueDateInput({value,onChange}:{value:DueDateValue;onChange:(value:DueDateValue)=>void}){
 return <View style={{gap:8}}><Text style={styles.label}>Due date *</Text><TextInput accessibilityLabel="Due date" style={styles.input} placeholder="DD/MM/YYYY" maxLength={10} value={value.date} onChangeText={date=>onChange({...value,date})}/><Text style={styles.label}>Due time *</Text><TextInput accessibilityLabel="Due time" style={styles.input} placeholder="HH:MM (24-hour)" maxLength={5} value={value.time} onChangeText={time=>onChange({...value,time})}/><Text style={styles.small}>Use your phone’s local date and time.</Text></View>;
}
