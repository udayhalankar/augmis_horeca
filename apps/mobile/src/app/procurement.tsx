import {useLocalSearchParams} from 'expo-router';
import {MobileProcurement} from '../components/procurement-workspace';
export default function ProcurementScreen(){const {area}=useLocalSearchParams<{area?:string}>();return <MobileProcurement area={area}/>;}
