'use client';
import Link from 'next/link';
import {useState,type ReactNode} from 'react';
import type {AdminRecord,ResourceDefinition} from '@nexahoreca/api-client';
import {DirectoryFrame,DirectorySummary,DirectoryBranch,DirectoryBadge} from '@/components/ui/directory';
import {DataTable} from '@/components/ui/data-table';
import {Button} from '@/components/ui/form';
import './access-directory.css';

type Props={section:'users'|'roles';catalog:ResourceDefinition[];definition:ResourceDefinition;rows:AdminRecord[];total:number;page:number;query:string;search:string;company:string;
 onSearch:(value:string)=>void;onSubmitSearch:()=>void;onPage:(page:number)=>void;onOpen:(row:AdminRecord)=>void;onAdd:()=>void;children:ReactNode;feedback:ReactNode};
const strings=(value:unknown)=>Array.isArray(value)?value.map(String):[];

/** Presentation only: data, authorization, searches and mutations belong to AdminWorkspace. */
export function AccessDirectory(p:Props){
 const [standard,setStandard]=useState(false);const users=p.section==='users';
 const active=p.rows.filter(row=>row.is_active).length,system=p.rows.filter(row=>row.system).length;
 const permissions=new Set(p.rows.flatMap(row=>strings(row.permissions))).size;
 const representedRoles=new Set(p.rows.flatMap(row=>strings(row.roles))).size;
 const stats=users?[
  {label:p.query?'Matching users':'Company users',value:p.total,detail:p.query?'Current search':'Company directory'},
  {label:'Active',value:active,detail:'On this page'},
  {label:'Inactive',value:p.rows.length-active,detail:'On this page'},
  {label:'Assigned roles',value:representedRoles,detail:'Distinct roles on this page'},
 ]:[{label:'Available roles',value:p.rows.length},{label:'System roles',value:system},{label:'Company roles',value:p.rows.length-system},{label:'Permissions',value:permissions,detail:'Distinct across available roles'}];
 function action(row:AdminRecord,preventToggle=false){return <button type="button" className="access-directory-action" onClick={e=>{if(preventToggle){e.preventDefault();e.stopPropagation();}p.onOpen(row);}}>{p.definition.can_manage&&!(p.section==='roles'&&row.system)?'Edit':'View'}</button>;}
 const badges=(names:string[])=>names.length?<div className="access-directory-badges">{names.map(name=><DirectoryBadge key={name}>{name}</DirectoryBadge>)}</div>:<span className="muted">No roles assigned</span>;
 const userTable=<DataTable label="User directory"><thead><tr><th>Name</th><th>Email</th><th>Current roles</th><th>Status</th><th>Actions</th></tr></thead><tbody>{p.rows.map(row=><tr key={row.id}><td><div className="access-directory-name"><span className="access-directory-avatar" aria-hidden="true">{String(row.full_name).split(/\s+/).map(word=>word[0]).slice(0,2).join('').toUpperCase()}</span><strong>{String(row.full_name)}</strong></div></td><td className="access-directory-email">{String(row.email)}</td><td>{badges(strings(row.roles))}</td><td><DirectoryBadge tone={row.is_active?'green':'amber'}>{row.is_active?'Active':'Inactive'}</DirectoryBadge></td><td>{action(row)}</td></tr>)}</tbody></DataTable>;
 const roleTable=<DataTable label="Roles directory" className="access-directory-roleTable"><thead><tr><th>Role</th><th>Scope</th><th>Permissions</th><th>Actions</th></tr></thead><tbody>{p.rows.map(row=><tr key={row.id}><td><strong>{String(row.name)}</strong><small>{String(row.code)}</small></td><td><DirectoryBadge tone={row.system?'muted':'blue'}>{row.system?'System':'Company'}</DirectoryBadge></td><td><details><summary>{strings(row.permissions).length} permissions</summary><div className="access-directory-permissions">{strings(row.permissions).map(code=><DirectoryBadge key={code} tone="muted">{code}</DirectoryBadge>)}</div></details></td><td>{action(row)}</td></tr>)}</tbody></DataTable>;
 return <DirectoryFrame standard={standard}>
  <Link className="back-link" href="/admin">← Administration</Link>
  <header className="access-directory-heading"><div><h1>Users &amp; Roles</h1><p>Company users, role assignments and access permissions.</p></div></header>
  <div className="access-directory-controls"><nav aria-label="Users and roles" className="access-directory-navigation">{p.catalog.filter(item=>['users','roles'].includes(item.key)).map(item=><Link key={item.key} href={'/admin/'+item.key} aria-current={item.key===p.section?'page':undefined}>{item.key==='users'?'Users':'Roles & permissions'}</Link>)}{p.catalog.some(item=>item.key==='users')&&<Link href="/admin/organisation">Organisation</Link>}</nav><div className="access-directory-viewSwitch" role="group" aria-label="Directory layout"><button type="button" aria-pressed={!standard} onClick={()=>setStandard(false)}>Directory view</button><button type="button" aria-pressed={standard} onClick={()=>setStandard(true)}>Table view</button></div></div>
  {p.feedback}{p.children}
  {!standard&&<><DirectorySummary items={stats}/><div className="access-directory-info"><strong>{p.company}</strong><span> · {users?'Users and their existing assigned roles. Active and inactive counts refer to the displayed page.':'Expand a role to review its permissions. System roles remain read only.'}</span></div></>}
  {!standard&&users&&<DirectoryBranch code="COMPANY" title={p.company} meta={<><DirectoryBadge tone="muted">{p.total} {p.query?'matching users':'users'}</DirectoryBadge><DirectoryBadge>{p.rows.length} displayed</DirectoryBadge></>}><p className="access-directory-roleCode">Roles represented on this page</p><div className="access-directory-badges">{Array.from(new Set(p.rows.flatMap(row=>strings(row.roles)))).map(name=><DirectoryBadge key={name}>{name} · {p.rows.filter(row=>strings(row.roles).includes(name)).length}</DirectoryBadge>)}</div>{!representedRoles&&<p className="muted">No roles assigned on this page.</p>}</DirectoryBranch>}
  <div className="access-directory-sectionHeading"><h2>{users?'User directory':'Roles & permissions'}</h2>{p.definition.can_manage&&<Button variant="secondary" onClick={p.onAdd}>+ Add {users?'user':'role'}</Button>}</div>
  {users?<div className="access-directory-surface"><form className="access-directory-toolbar" onSubmit={e=>{e.preventDefault();p.onSubmitSearch();}}><input aria-label="Search administration records" value={p.search} placeholder="Search name or email" onChange={e=>p.onSearch(e.target.value)}/><Button variant="secondary" type="submit">Search</Button></form>{userTable}{!p.rows.length&&<p className="access-directory-empty">No records found. New records will appear here.</p>}<div className="access-directory-pagination"><Button variant="secondary" disabled={p.page===1} onClick={()=>p.onPage(p.page-1)}>Previous</Button><span>Page {p.page} · {p.total} records{p.query&&' matching your search'}</span><Button variant="secondary" disabled={p.page*25>=p.total} onClick={()=>p.onPage(p.page+1)}>Next</Button></div></div>:standard?<div className="access-directory-surface">{roleTable}</div>:<>{p.rows.map(row=><DirectoryBranch expanded={false} key={row.id} code={row.system?'SYSTEM':'COMPANY'} title={String(row.name)} meta={<><DirectoryBadge tone="muted">{strings(row.permissions).length} permissions</DirectoryBadge>{action(row,true)}</>}><p className="access-directory-roleCode">Role code: {String(row.code)}{row.system?' · Read-only system role':''}</p><div className="access-directory-permissions">{strings(row.permissions).map(code=><DirectoryBadge key={code} tone="muted">{code}</DirectoryBadge>)}</div>{!strings(row.permissions).length&&<p className="muted">No permissions assigned.</p>}</DirectoryBranch>)}{!p.rows.length&&<div className="access-directory-surface"><p className="access-directory-empty">No records found. New records will appear here.</p></div>}</>}
 </DirectoryFrame>;
}
