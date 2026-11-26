import type {ReactNode} from 'react';
import './directory.css';

/** Opt-in directory presentation. Styles never reach outside this frame. */
export function DirectoryFrame({children,standard=false}:{children:ReactNode;standard?:boolean}){
 return <section className={`ui-directory-frame ${standard?'ui-directory-standard':'ui-directory-reference'}`}>{children}</section>;
}

export function DirectorySummary({items}:{items:{label:string;value:ReactNode;detail?:string}[]}){
 return <div className="ui-directory-metrics">{items.map(item=><article className="ui-directory-metric" key={item.label}><strong>{item.value}</strong><span>{item.label}</span>{item.detail&&<small>{item.detail}</small>}</article>)}</div>;
}

export function DirectoryBranch({title,code,meta,children,expanded=true}:{title:string;code:string;meta:ReactNode;children:ReactNode;expanded?:boolean}){
 return <details className="ui-directory-branch" open={expanded}><summary><span className="ui-directory-branchIdentity"><span className="ui-directory-tag">{code}</span><strong>{title}</strong></span><span className="ui-directory-branchMeta">{meta}</span></summary><div className="ui-directory-branchBody">{children}</div></details>;
}

export function DirectoryBadge({children,tone='blue'}:{children:ReactNode;tone?:'blue'|'green'|'muted'|'amber'}){
 return <span className={`ui-directory-badge ui-directory-${tone}`}>{children}</span>;
}
