/* Read-only acceptance against this project's explicitly provisioned India demo. */
const fs=require('node:fs'),path=require('node:path');
const {chromium}=require('playwright');
const root=path.resolve(__dirname,'..'),origin='http://127.0.0.1:4000';
(async()=>{
 const owner=JSON.parse(fs.readFileSync(path.join(root,'var/demo-india-v1/private-logins.json'),'utf8')).find(r=>r.email.startsWith('ananya.rao@'));
 const browser=await chromium.launch({channel:'msedge',headless:true});const context=await browser.newContext({baseURL:origin});const errors=[],verified=[];
 try{
  const login=await context.request.post('/api/auth/login',{headers:{Origin:origin},data:{email:owner.email,password:owner.password}});if(!login.ok())throw Error('Demo login failed.');
  for(const endpoint of ['approvals/processes','srm/agreements','crm/discovery/policy','operations/dashboard/sourcing','operations/dashboard/procurement','commerce/admin/settings']){
   const r=await context.request.get('/api/'+endpoint);if(!r.ok())throw Error(endpoint+' returned '+r.status());verified.push(endpoint);
  }
  const page=await context.newPage();page.on('pageerror',e=>errors.push(e.message));
  for(const [url,title] of [['/procurement/sourcing?section=agreements','Approved repeat-purchase sources'],['/approvals','Approval centre']]){
   await page.goto(url);await page.getByRole('heading',{name:title,exact:true}).waitFor();verified.push(url);
  }
  await page.goto('/crm');await page.getByRole('tab',{name:'Discover nearby businesses',exact:true}).click();await page.getByRole('heading',{name:'Discover nearby businesses',exact:true}).waitFor();verified.push('CRM discovery, no external search');
  await page.screenshot({path:path.join(root,'artifacts/es11-20-live-discovery.png')});
  await page.goto('/wms');await page.getByRole('tab',{name:'Waiting orders',exact:true}).click();await page.getByRole('heading',{name:'Waiting storefront orders',exact:true}).waitFor();verified.push('Waiting orders, no allocation command');
  fs.writeFileSync(path.join(root,'artifacts/es11-20-live-browser.json'),JSON.stringify({verified,pageErrors:errors,businessRecordsChanged:false},null,2));
  if(errors.length)throw Error('Browser runtime errors; inspect acceptance artifact.');console.log('Live demo: '+verified.length+' API/screens verified without page errors. No business transaction or external discovery search submitted.');
 }finally{await context.request.post('/api/auth/logout',{headers:{Origin:origin}}).catch(()=>{});await context.close();await browser.close();}
})().catch(e=>{console.error(e.message.split('\n')[0]);process.exit(1);});
