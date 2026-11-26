import {randomUUID} from 'node:crypto';
import {test,expect} from '@playwright/test';
import {setup,account,post,origin,open,detail} from './procurement-fixtures';

test('closed auction comparison and independent award create one standard purchase order',async({page,browser})=>{
 test.setTimeout(240000);
 const data=await setup(page);const manager=await account(browser,data.users.procurement_manager.email);const vendor=await account(browser,data.users.supplier.email,true);
 let second:Awaited<ReturnType<typeof account>>|undefined;
 try{
  const category=await post(page,'masters/product-categories',{code:'LIVE-PC-'+data.stamp,name:'Certified cups '+data.stamp});
  const capability=await post(page,'masters/supplier-categories',{code:'LIVE-SC-'+data.stamp,name:'Cup manufacturing '+data.stamp});
  for(const [resource,record,values]of [['products',data.product,{category_id:category.id}],['suppliers',data.supplier,{onboarding_status:'completed',supplied_category_ids:[capability.id]}]]as const){
   const r=await page.request.put(`/api/masters/${resource}/${record.id}`,{headers:{Origin:origin},data:{...record.values,...values}});expect(r.status(),await r.text()).toBe(200);
  }
  const supplier2=await post(page,'masters/suppliers',{code:'LIVE-SUP-'+data.stamp,name:'Second approved cup supplier '+data.stamp,legal_name:'Second approved supplier',status:'approved',onboarding_status:'completed',supplied_category_ids:[capability.id]});
  const roles=await(await page.request.get('/api/admin/roles')).json();const role=roles.find((r:{code:string})=>r.code==='supplier');
  const user2=await post(page,'admin/users',{email:'live-second-'+data.stamp+'@example.com',full_name:'Second designated bidder',password:'Browser-test-only!2026',is_active:true,role_ids:[role.id]});
  await post(page,'srm/access',{command_id:randomUUID(),supplier_id:supplier2.id,user_id:user2.id});second=await account(browser,user2.email,true);
  const demand=await post(page,'srm/requirements',{command_id:randomUUID(),product_id:data.product.id,warehouse_id:data.wh.id,quantity:12,needed_on:data.due});
  let pr=await post(page,'srm/requisitions',{command_id:randomUUID(),needed_on:data.due,lines:[{requirement_id:demand.id,quantity:12}]});
  pr=await post(page,`srm/documents/${pr.id}/submit`,{command_id:randomUUID(),version:pr.version});
  pr=await post(manager.page,`srm/documents/${pr.id}/review`,{command_id:randomUUID(),version:pr.version,decision:'approve',note:'Independent PR approval'});
  const owner=(await(await page.request.get('/api/auth/me')).json()).id;
  const opens=new Date(Date.now()+60000);const closes=new Date(opens.getTime()+60000);
  let auction=await post(page,'auctions',{command_id:randomUUID(),title:'Live cup auction '+data.stamp,owner_id:owner,source_id:pr.id,payment_term_id:data.term.id,required_on:data.due,
   opens_at:opens.toISOString(),closes_at:closes.toISOString(),evaluation_policy:'delivered_net_full_basket_v1',charges_tax_rate:'18',savings_baseline:{amount:'9000',reference:'Verified comparable packaging budget '+data.stamp,recorded_on:data.today},minimum_reduction:'5',extension_window_seconds:0,extension_duration_seconds:0,maximum_extensions:0,
   lots:[{name:'Bidding cup lot',source_line_ids:pr.lines.map((l:{id:string})=>l.id),specifications:'Food-contact cups, approved dimensions and material',starting_price:'10000'}]});
  auction=await post(page,`auctions/${auction.id}/submit`,{command_id:randomUUID(),version:auction.version});
  const requests=await(await manager.page.request.get('/api/approvals/requests?view=all&approval_type=auction_configuration')).json();
  const approval=requests.items.find((r:{source_id:string;status:string})=>r.source_id===auction.id&&r.status==='pending');
  await post(manager.page,`approvals/requests/${approval.id}/decision`,{command_id:randomUUID(),version:approval.version,action:'approve',note:'Independent live auction rules approval'});
  auction=await(await page.request.get('/api/auctions/'+auction.id)).json();
  auction=await post(page,`auctions/${auction.id}/publish`,{command_id:randomUUID(),version:auction.version});
  await vendor.page.setViewportSize({width:390,height:844});
  const parties=[{supplier:data.supplier.id,user:data.users.supplier.id,page:vendor.page},{supplier:supplier2.id,user:user2.id,page:second.page}];const invitations=[];
  for(const party of parties){
   let invitation=await post(page,`auctions/${auction.id}/participants`,{command_id:randomUUID(),revision:1,supplier_id:party.supplier,contact_id:party.user});
   invitation=await post(manager.page,`auctions/${auction.id}/participants/${invitation.id}/qualify`,{command_id:randomUUID(),version:invitation.version,decision:'qualified',coverage:[{product_category_id:category.id,supplier_category_id:capability.id}],note:'Food-contact specification and manufacturing capability verified'});
   const detail=await(await party.page.request.get('/api/supplier/auctions/'+invitation.id)).json();
   expect(detail.config.savings_baseline).toBeUndefined();
   invitations.push(invitation);
   await party.page.goto('/supplier/auctions');await party.page.getByRole('row').filter({hasText:auction.code}).getByRole('button',{name:'Review invitation',exact:true}).click();
   await party.page.getByLabel('Accept current auction terms',{exact:true}).check();
   await party.page.getByRole('button',{name:'Accept terms & confirm participation',exact:true}).click();
   await expect(party.page.getByRole('dialog')).toContainText('Participation: confirmed');
  }
  const room=vendor.page.getByRole('dialog');const room2=second.page.getByRole('dialog');
  await expect(room.getByText('Status: live',{exact:true})).toBeVisible({timeout:60000});
  await room.getByLabel('Bidding cup lot · Net delivered lot total (INR)',{exact:true}).fill('7300.00');
  await room.getByLabel(/Unit price \(INR\)/).fill('600');
  await room.getByLabel('Bidding cup lot · Included freight (INR)',{exact:true}).fill('100');
  await room.getByRole('button',{name:'Submit bid',exact:true}).click();await expect(room.getByRole('heading',{name:'Bid accepted',exact:true})).toBeVisible();
  const fresh=second.page.waitForResponse(r=>r.url().endsWith('/room')&&r.request().method()==='GET');
  await room2.getByRole('button',{name:'Refresh bidding room',exact:true}).click();expect((await fresh).status()).toBe(200);
  await room2.getByLabel('Bidding cup lot · Net delivered lot total (INR)',{exact:true}).fill('7190.00');
  await room2.getByLabel(/Unit price \(INR\)/).fill('590');
  await room2.getByLabel('Bidding cup lot · Included freight (INR)',{exact:true}).fill('110');
  await room2.getByRole('button',{name:'Submit bid',exact:true}).click();await expect(room2.getByRole('heading',{name:'Bid accepted',exact:true})).toBeVisible();
  await expect(room.getByText('Status: closed',{exact:true})).toBeVisible({timeout:90000});
  await page.goto('/auctions');await page.getByRole('row').filter({hasText:auction.code}).getByRole('button',{name:'View auction',exact:true}).click();
  const table=page.getByRole('region',{name:'Final auction comparison',exact:true});await expect(table).toContainText('Recommended');await expect(table).toContainText('8,484.20');
  await table.getByRole('button',{name:'Recommend '+supplier2.values.name,exact:true}).click();
  let dialog=page.getByRole('dialog',{name:'Recommend auction award',exact:true});await expect(dialog).toContainText('590');
  await dialog.getByLabel('Selection justification',{exact:true}).fill('Best eligible delivered net basket; required delivery and specifications verified.');
  await dialog.getByRole('button',{name:'Submit award for approval',exact:true}).click();await expect(dialog).toHaveCount(0);
  const all=await(await manager.page.request.get('/api/approvals/requests?view=all&approval_type=auction_award')).json();
  const request=all.items.find((r:{context:{summary:{auction:string}};status:string})=>r.status==='pending'&&r.context.summary.auction===auction.code);
  expect(request).toBeTruthy();
  const self=await page.request.post('/api/approvals/requests/'+request.id+'/decision',{headers:{Origin:origin},data:{command_id:randomUUID(),version:request.version,action:'approve',note:'Disallowed self approval'}});expect(self.status()).toBe(403);
  await manager.page.goto('/approvals');await manager.page.getByLabel('Search records',{exact:true}).fill(request.code);
  await manager.page.getByRole('row').filter({hasText:request.code}).getByRole('button',{name:'Review details',exact:true}).click();
  dialog=manager.page.getByRole('dialog');await expect(dialog).toContainText(/selected supplier/i);await expect(dialog).toContainText(supplier2.values.name);
  await dialog.getByRole('button',{name:'Approve',exact:true}).click();await dialog.getByLabel('Reason / clarification',{exact:true}).fill('Independent award comparison, supplier qualification and source quantities checked.');
  const decision=manager.page.waitForResponse(r=>r.url().endsWith('/decision')&&r.request().method()==='POST');await dialog.getByRole('button',{name:'Submit',exact:true}).click();expect((await decision).status()).toBe(200);
  await page.getByRole('button',{name:'Refresh evaluation',exact:true}).click();
  const awarded=await(await page.request.get('/api/auctions/'+auction.id+'/evaluation')).json();const award=awarded.awards[0];expect(award.status).toBe('approved');expect(award.purchase_order_id).toBeTruthy();
  const po=await(await page.request.get('/api/srm/documents/purchase-orders/'+award.purchase_order_id)).json();expect(po.status).toBe('draft');expect(Number(po.total_amount)).toBe(8484.2);expect(Number(po.lines[0].quantity)).toBe(12);expect(Number(po.lines[0].unit_price)).toBe(590);
  const duplicate=await post(page,'srm/purchase-orders',{command_id:randomUUID(),award_id:po.parent_id});expect(duplicate.id).toBe(po.id);
  const notices=await(await vendor.page.request.get('/api/supplier/auctions/notices')).json();expect(JSON.stringify(notices)).toContain('not selected');expect(JSON.stringify(notices)).not.toContain(supplier2.values.name);
  await page.goto('/auctions');await page.getByRole('tab',{name:'Dashboard & reports',exact:true}).click();
  await expect(page.getByRole('heading',{name:'Auction dashboard',exact:true})).toBeVisible();
  await page.getByRole('tab',{name:'Supplier participation & activity',exact:true}).click();
  await expect(page.getByRole('row').filter({hasText:auction.code})).toContainText('2 / 2');
  await page.getByRole('tab',{name:'Movement & savings',exact:true}).click();
  const dashboardRow=page.getByRole('row').filter({hasText:auction.code});await expect(dashboardRow).toContainText('1,810.00');await expect(dashboardRow).toContainText(po.code);
  await page.getByText(auction.code+' · Accepted price movement',{exact:true}).click();await expect(page.getByRole('img',{name:auction.code+' accepted net basket price movement'})).toBeVisible();
  for(const format of ['CSV','Excel']){
   await page.getByLabel('Auction export report',{exact:true}).selectOption('awards');const download=page.waitForEvent('download');await page.getByRole('button',{name:'Export auction '+format,exact:true}).click();
   const file=await download;expect(file.suggestedFilename()).toBe('nexahoreca-auction-awards.'+(format==='CSV'?'csv':'xlsx'));await file.saveAs('artifacts/step28-browser-awards.'+(format==='CSV'?'csv':'xlsx'));
  }
  await page.screenshot({path:'artifacts/step28-auction-dashboard.png',fullPage:true});
  expect((await vendor.page.request.get('/api/auctions/analytics')).status()).toBe(403);
  expect((await vendor.page.request.get('/api/auctions/export/awards/csv')).status()).toBe(403);
  await page.setViewportSize({width:390,height:844});expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);await page.screenshot({path:'artifacts/step28-dashboard-narrow.png'});
  await page.setViewportSize({width:1280,height:900});await open(page,'po',po.id,po.code);await expect(detail(page)).toContainText('590');await page.screenshot({path:'artifacts/step27-standard-po.png'});
 }finally{await manager.context.close();await vendor.context.close();if(second)await second.context.close();}
});
