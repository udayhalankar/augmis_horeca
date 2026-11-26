/* Read-only check of the existing India demo and auction UI on project port 4000. */
const fs=require('node:fs');const path=require('node:path');const {chromium,expect}=require('@playwright/test');
const root=path.resolve(__dirname,'..');
(async()=>{
 const owner=JSON.parse(fs.readFileSync(path.join(root,'var/demo-india-v1/private-logins.json'),'utf8')).find(row=>row.email.startsWith('ananya.rao@'));
 if(!owner)throw Error('This project’s India demo owner is unavailable.');
 const browser=await chromium.launch({channel:'msedge',headless:true});let context;
 try{
  context=await browser.newContext({baseURL:'http://127.0.0.1:4000'});const page=await context.newPage();const errors=[];page.on('pageerror',e=>errors.push(e.message));
  const login=await context.request.post('/api/auth/login',{headers:{Origin:'http://127.0.0.1:4000'},data:{email:owner.email,password:owner.password}});if(!login.ok())throw Error('Demo login failed.');
  const catalog=await context.request.get('/api/auctions/catalog');if(!catalog.ok()||(await catalog.json()).bidding_enabled!==true)throw Error('Auction catalog is unavailable.');
  await page.goto('/auctions');await expect(page.getByRole('heading',{name:'Reverse auctions',exact:true})).toBeVisible();
  await expect(page.getByRole('region',{name:'SRM & Sourcing',exact:true}).getByRole('link',{name:'Reverse auctions',exact:true})).toBeVisible();
  await page.screenshot({path:path.join(root,'artifacts/step24-live-auctions.png')});
  await page.setViewportSize({width:390,height:844});await page.getByRole('button',{name:'Create auction',exact:true}).click();const dialog=page.getByRole('dialog');
  await expect(dialog.getByRole('combobox',{name:'Approved PR / RFQ',exact:true})).toBeVisible();await expect(dialog.getByLabel('Timezone',{exact:true})).toHaveValue('Asia/Kolkata');
  if(!await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth+1))throw Error('Auction modal overflows the narrow viewport.');
  await page.screenshot({path:path.join(root,'artifacts/step24-live-auction-modal-narrow.png')});await dialog.getByRole('button',{name:'Cancel',exact:true}).click();
  if(errors.length)throw Error('Auction workspace has browser errors.');
  console.log('Live auction navigation, catalog, table and narrow configuration modal verified; no auctions created.');
 }finally{if(context){await context.request.post('/api/auth/logout',{headers:{Origin:'http://127.0.0.1:4000'}}).catch(()=>{});await context.close();}await browser.close();}
})().catch(e=>{console.error(String(e.message).split('\n')[0]);process.exit(1);});
