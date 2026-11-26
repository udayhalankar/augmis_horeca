const ts=require('typescript'),fs=require('fs'),path=require('path');
const root='apps/web/src/components';
const skip=new Set(['auctions/supplier-auctions.tsx','ui/form-dialog.tsx']);
const compact=new Set(['masters/organisation-workspace.tsx','masters/security-workspace.tsx','events/workspace.tsx','commerce/administration.tsx','auctions/live.tsx','auctions/participants.tsx','sales/sales-administration.tsx','ui/component-guide.tsx']);
const conditions={'approvals/workspace.tsx':"modal!=='detail'",'customer-service/workspace.tsx':'!!action','documents/workspace.tsx':"modal!=='detail'",'finance/workspace.tsx':'!!modal.action','logistics/workspace.tsx':'!!a','work/workspace.tsx':"modal!=='detail'"};
let total=0;
function walk(dir){for(const entry of fs.readdirSync(dir,{withFileTypes:true})){const file=path.join(dir,entry.name);if(entry.isDirectory()){walk(file);continue;}if(!file.endsWith('.tsx'))continue;const rel=path.relative(root,file).replaceAll('\\','/');if(skip.has(rel))continue;
const source=fs.readFileSync(file,'utf8'),ast=ts.createSourceFile(file,source,99,true,4),edits=[];
function visit(n){if(ts.isJsxElement(n)&&n.openingElement.tagName.getText(ast)==='RecordDialog'){
 const forms=[];function find(x){if(ts.isJsxElement(x)&&x.openingElement.tagName.getText(ast)==='form')forms.push(x);else ts.forEachChild(x,find);}n.children.forEach(find);
 if(!forms.length)return;
 if(rel==='auctions/workspace.tsx'&&!n.openingElement.getText(ast).includes("title={initial?"))return;
 edits.push([n.openingElement.tagName.getStart(ast),n.openingElement.tagName.end,'FormDialogFrame'],[n.closingElement.tagName.getStart(ast),n.closingElement.tagName.end,'FormDialogFrame']);
 const extra=(compact.has(rel)?' size="compact"':'')+(conditions[rel]?' formAppearance={'+conditions[rel]+'}':'');
 edits.push([n.openingElement.end-1,n.openingElement.end-1,extra]);
 for(const form of forms){const children=form.children.filter(c=>!ts.isJsxText(c)||c.text.trim());let footer=children.at(-1);const tag=ts.isJsxElement(footer)?footer.openingElement.tagName.getText(ast):'';
 let footerNodes=[];
 if(tag==='FormActions'||tag==='div'&&footer.openingElement.getText(ast).includes('form-actions'))footerNodes=[footer];
 else if(rel==='crm/crm-workspace.tsx')footerNodes=children.slice(-2);
 else if(tag==='button')footerNodes=[footer];
 else throw Error('Missing footer '+rel);
 const footerText=footerNodes.map(c=>c.getText(ast)).join('');
 edits.push([form.openingElement.tagName.getStart(ast),form.openingElement.tagName.end,'DialogForm'],[form.closingElement.tagName.getStart(ast),form.closingElement.tagName.end,'DialogForm'],[form.openingElement.end-1,form.openingElement.end-1,' footer={<>'+footerText+'</>}']);
 for(const c of footerNodes)edits.push([c.getStart(ast),c.end,'']);
 }total++;
 return;
 }ts.forEachChild(n,visit);}visit(ast);
if(edits.length){edits.sort((a,b)=>b[0]-a[0]);let out=source;for(const [start,end,text]of edits)out=out.slice(0,start)+text+out.slice(end);
 const existing=out.match(/import\s*\{([^}]+)\}\s*from\s*(['"])([^'"]*\/form-dialog)\2;/);
 if(existing){out=out.replace(existing[0],existing[0].replace('{','{FormDialogFrame,DialogForm,'));}
 else{const ui=rel.startsWith('ui/')?'./form-dialog':'../ui/form-dialog';out=out.replace(/(import[^;]+;)/,'$1\nimport {FormDialogFrame,DialogForm} from '+JSON.stringify(ui)+';');}
 // Keep RecordDialog imported only for remaining detail views.
 if(!out.includes('<RecordDialog'))out=out.replace(/^import\s*\{RecordDialog\}\s*from\s*['"][^'"]+['"];?\r?\n/gm,'');
 fs.writeFileSync(file,out,'utf8');console.log(rel);
}}
}walk(root);console.log('Adopted '+total+' dialogs');
