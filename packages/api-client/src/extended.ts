import type {Schema} from './index';
export type DiscoveryArea={territory_id:string;territory:string;location_id:string;radius_metres:number};
export type DiscoveryPolicy={enabled:boolean;provider_terms_acknowledged:boolean;maximum_radius_metres:number;areas:DiscoveryArea[];reason?:string;version:number|null;can_manage:boolean;provider:string;attribution:string;coverage:string;schema?:Schema};
export type DiscoveryBusiness={provider_id:string;name:string;latitude:number;longitude:number;category:string;address:string;phone:string;distance_metres:number;source:string;source_as_of:string|null;fetched_at:string;existing_matches:{kind:string;id:string|null;name:string;owner:string;status:string;match:string}[]};
export type DiscoveryResponse={items:DiscoveryBusiness[];cached:boolean;as_of:string;attribution:string;coverage:string;truncated:boolean;capture:string};
export type FulfilmentPlan={requires_acknowledgement?:boolean;policy:string;notice?:string;lines:{product:string;uom:string;requested?:string;unavailable_quantity?:string;estimated_lead_days?:number|null;expected_dispatch_date?:string|null;ordered?:string;allocated?:string;waiting?:string}[]};

export type ProcessQueuePage={processes:Record<string,number>;items:{id:string;process:string;reference:string;stage:string;module:string;amount?:string;currency?:string;due_at:string|null;source_path:string;can_decide:boolean;review_basis:string}[];total:number;page:number;page_size:number;as_of:string};
