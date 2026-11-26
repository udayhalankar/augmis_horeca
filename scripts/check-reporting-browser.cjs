/* Read-only report acceptance of this project's designated demo on port 4000. */
const fs=require('node:fs');
const path=require('node:path');
const {chromium}=require('playwright');
const root=path.resolve(__dirname,'..');
(async()=>{
 const credentials=JSON.parse(fs.readFileSync(path.join(root,'var/demo-india-v1/private-logins.json'),'utf8'));
 const owner=credentials.find(c=>c.email.startsWith('ananya.rao@'));
 const browser=await chromium.launch({channel:'msedge',headless:true});let context;
 try{
  context=await browser.newContext({baseURL:'http://127.0.0.1:4000'});const page=await context.newPage();
  const errors=[];page.on('pageerror',error=>errors.push(error.message));
  const login=await context.request.post('/api/auth/login',{headers:{Origin:'http://127.0.0.1:4000'},data:{email:owner.email,password:owner.password}});
  if(!login.ok())throw Error('Designated demo login failed.');
  const reportResponse=await context.request.get('/api/reports/run/sales-orders');if(!reportResponse.ok())throw Error('Demo reporting API unavailable.');
  const current=await reportResponse.json();const start=new Date(current.ends_on+'T12:00:00Z');start.setUTCDate(start.getUTCDate()-90);const starts_on=start.toISOString().slice(0,10);
  await page.goto('/reports');await page.getByRole('region',{name:'Report results',exact:true}).waitFor();
  await page.getByLabel('Report',{exact:true}).selectOption('invoiced-sales');await page.getByRole('region',{name:'Report results',exact:true}).waitFor();
  await page.getByLabel('Period start',{exact:true}).fill(starts_on);await page.getByLabel('Group results by',{exact:true}).selectOption('territory');await page.getByRole('button',{name:'Run report',exact:true}).click();
  await page.getByRole('region',{name:'Report groups',exact:true}).waitFor();await page.getByRole('region',{name:'Report results',exact:true}).waitFor();
  await page.screenshot({path:path.join(root,'artifacts/step17-demo-revenue-report.png'),fullPage:true});
  for(const format of ['CSV','Excel']){
   const event=page.waitForEvent('download');await page.getByRole('button',{name:'Export '+format,exact:true}).click();const download=await event;
   if(await download.failure())throw Error('Demo '+format+' download failed.');
   await download.saveAs(path.join(root,'artifacts/step17-demo-invoiced-sales.'+(format==='CSV'?'csv':'xlsx')));
  }
  await page.setViewportSize({width:390,height:844});await page.getByRole('region',{name:'Report results',exact:true}).getByRole('button',{name:'View record',exact:true}).first().click();
  await page.getByRole('dialog').waitFor();await page.screenshot({path:path.join(root,'artifacts/step17-demo-report-narrow.png')});
  if(errors.length)throw Error('Report page error: '+errors.join('; '));
  console.log('Live India demo reporting, territory groups, CSV/Excel downloads and narrow-screen record details verified on port 4000.');
 }finally{
  if(context){await context.request.post('/api/auth/logout',{headers:{Origin:'http://127.0.0.1:4000'}}).catch(()=>{});await context.close();}
  await browser.close();
 }
})().catch(error=>{console.error(String(error.message).split('\n')[0]);process.exit(1);});
