"use client";

import {useState} from 'react';
import {FormDialogFrame,DialogForm} from "./form-dialog";
import {SchemaFields} from '@/components/masters/schema-form';
import {Button, FormActions} from './form';
import {Panel} from './panel';
import {RecordTable} from './data-table';
import {WorkspaceTabs} from './workspace-tabs';
import {TableHeader} from './table-header';

export function ComponentGuide() {
  const [tab, setTab] = useState('forms');
  const [values, setValues] = useState<Record<string, unknown>>({name: '', code: '', enabled: true});
  const [notice, setNotice] = useState('');
  const [creating, setCreating] = useState(false);
  return <div><div className="page-heading"><div><p className="eyebrow">DESIGN FOUNDATION</p><h1>Component guide</h1><p className="muted">Common forms, tables, tabs and actions used throughout the browser application.</p></div></div>
    <WorkspaceTabs label="Component examples" items={[{key:'forms',label:'Forms'}, {key:'tables',label:'Tables'}, {key:'actions',label:'Buttons & states'}]} value={tab} onChange={setTab}>
      {tab === 'forms' && <Panel><h2>Form layout</h2><p>Preview only. These values are never saved as business records.</p><form onSubmit={event => {event.preventDefault();setNotice('Preview validated. No business record was created.');}}>
        <SchemaFields schema={{type:'object',required:['name','code'],properties:{name:{type:'string',label:'Business name'},code:{type:'string',label:'Registration code'},enabled:{type:'boolean',label:'Accept registrations'},notes:{type:'string',label:'Notes'}}}} value={values} onChange={setValues}/>
        <FormActions><Button variant="secondary" onClick={() => {setValues({name:'',code:'',enabled:true});setNotice('');}}>Reset preview</Button><Button type="submit">Validate preview</Button></FormActions>
        {notice && <p role="status" className="success-notice">{notice}</p>}
      </form></Panel>}
      {tab === 'tables' && <Panel><TableHeader title="Record table" actions={<Button onClick={()=>setCreating(true)}>New example record</Button>}/><p>Use the create action above this table to open its form in a modal.</p><RecordTable label="Example records" headings={['Record','Description','Status']} rows={[[<strong key="name">Example record</strong>,'Component preview only',<span key="status" className="badge success">Active</span>]]}/><h3>Empty table</h3><RecordTable label="Empty example" headings={['Record','Status']} rows={[]}/>{creating&&<FormDialogFrame title="New example record" onClose={()=>setCreating(false)}><DialogForm onSubmit={event=>{event.preventDefault();setCreating(false);}} footer={<><FormActions><Button variant="secondary" onClick={()=>setCreating(false)}>Cancel</Button><Button type="submit">Complete preview</Button></FormActions></>}><p>Preview only. No business record will be created.</p><SchemaFields schema={{required:['name'],properties:{name:{type:'string',label:'Example name'}}}} value={values} onChange={setValues}/></DialogForm></FormDialogFrame>}</Panel>}
      {tab === 'actions' && <Panel><h2>Buttons & states</h2><p>Primary actions use teal; secondary actions use an outline. Tabs use an underline.</p><FormActions><Button variant="text">Text action</Button><Button variant="secondary">Secondary action</Button><Button disabled>Unavailable action</Button><Button>Primary action</Button></FormActions><p className="success-notice">Example success message</p><p className="form-error">Example validation message</p></Panel>}
    </WorkspaceTabs>
  </div>;
}
