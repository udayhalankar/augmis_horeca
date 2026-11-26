/* Read-only supplier portal smoke test against this project's existing demo. */
const fs=require('node:fs');const path=require('node:path');const {chromium,expect}=require('@playwright/test');
const root=path.resolve(__dirname,'..');
(async()=>{
 const logins=JSON.parse(fs.readFileSync(path.join(root,'var/demo-india-v1/private-logins.json'),'utf8'));
 const person=logins.find(r=>String(r.role).toLowerCase()==='supplier');
 if(!person)throw Error('The project demo supplier login is unavailable.');
 const browser=await chromium.launch({channel:'msedge',headless:true});let context;
 try{
  context=await browser.newContext({baseURL:'http://127.0.0.1:4000'});const page=await context.newPage();const errors=[];page.on('pageerror',e=>errors.push(e.message));
  const login=await context.request.post('/api/auth/login',{headers:{Origin:'http://127.0.0.1:4000'},data:{email:person.email,password:person.password}});
  if(!login.ok())throw Error('The project demo supplier login failed.');
  await page.goto('/supplier');await page.getByRole('link',{name:'My auction invitations',exact:true}).click();
  await expect(page.getByRole('heading',{name:'My auction invitations',exact:true})).toBeVisible();
  await expect(page.getByRole('heading',{name:'Auction notifications',exact:true})).toBeVisible();
  const invitations=await context.request.get('/api/supplier/auctions');if(!invitations.ok()||!Array.isArray(await invitations.json()))throw Error('Supplier invitation API is unavailable.');
  if((await context.request.get('/api/work/catalog')).status()!==403)throw Error('Supplier unexpectedly has internal task access.');
  await page.setViewportSize({width:390,height:844});await page.screenshot({path:path.join(root,'artifacts/step25-live-supplier-narrow.png')});
  if(!await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1))throw Error('Supplier auction page overflows the viewport.');
  if(errors.length)throw Error('Supplier auction page reported browser errors.');
  console.log('Live supplier auction portal, invitation API, narrow viewport and internal-task isolation verified; no invitations or business records created.');
 }finally{if(context){await context.request.post('/api/auth/logout',{headers:{Origin:'http://127.0.0.1:4000'}}).catch(()=>{});await context.close();}await browser.close();}
})().catch(e=>{console.error(String(e.message).split('\n')[0]);process.exit(1);});
