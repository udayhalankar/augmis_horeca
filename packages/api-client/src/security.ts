export type SecurityPolicy={password_min_length:number;password_rule:string;password_max_length:number;idle_minutes:number;absolute_days:number;access_minutes:number;refresh_rotation:boolean;backend_authorization:boolean};
export type ActiveSession={id:string;client_name:string;created_at:string;last_seen_at:string;expires_at:string};
