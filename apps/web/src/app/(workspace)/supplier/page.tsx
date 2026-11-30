import {ProcurementWorkspace} from '@/components/procurement/workspace';
import Link from 'next/link';
import {Gavel} from 'lucide-react';
export default function SupplierPage(){return <><div className="page-actions"><Link className="button-secondary" href="/supplier/auctions"><Gavel className="button-icon" aria-hidden="true"/>My auction invitations</Link></div><ProcurementWorkspace portal /></>;}
