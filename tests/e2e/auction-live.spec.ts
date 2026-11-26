import {randomUUID} from 'node:crypto';
import {test,expect} from '@playwright/test';
import {setup,account,post,origin} from './procurement-fixtures';

test('live room recovers a lost acknowledgement, updates private ranks and respects pause cancellation and offline state',async({page,browser})=>{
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
  const opens=new Date(Date.now()+45000);const closes=new Date(opens.getTime()+180000);
  let auction=await post(page,'auctions',{command_id:randomUUID(),title:'Live cup auction '+data.stamp,owner_id:owner,source_id:pr.id,payment_term_id:data.term.id,required_on:data.due,
   opens_at:opens.toISOString(),closes_at:closes.toISOString(),minimum_reduction:'5',extension_window_seconds:15,extension_duration_seconds:15,maximum_extensions:2,
   lots:[{name:'Bidding cup lot',source_line_ids:pr.lines.map((l:{id:string})=>l.id),specifications:'Food-contact cups, approved dimensions and material',starting_price:'10000'}]});
  auction=await post(page,`auctions/${auction.id}/submit`,{command_id:randomUUID(),version:auction.version});
  const requests=await(await manager.page.request.get('/api/approvals/requests?view=all&approval_type=auction_configuration')).json();
  const approval=requests.items.find((r:{source_id:string;status:string})=>r.source_id===auction.id&&r.status==='pending');
  await post(manager.page,`approvals/requests/${approval.id}/decision`,{command_id:randomUUID(),version:approval.version,action:'approve',note:'Independent live auction rules approval'});
  auction=await(await page.request.get('/api/auctions/'+auction.id)).json();
  auction=await post(page,`auctions/${auction.id}/publish`,{command_id:randomUUID(),version:auction.version});
  const parties=[{supplier:data.supplier.id,user:data.users.supplier.id,page:vendor.page},{supplier:supplier2.id,user:user2.id,page:second.page}];const invitations=[];
  for(const party of parties){
   let invitation=await post(page,`auctions/${auction.id}/participants`,{command_id:randomUUID(),revision:1,supplier_id:party.supplier,contact_id:party.user});
   invitation=await post(manager.page,`auctions/${auction.id}/participants/${invitation.id}/qualify`,{command_id:randomUUID(),version:invitation.version,decision:'qualified',coverage:[{product_category_id:category.id,supplier_category_id:capability.id}],note:'Food-contact specification and manufacturing capability verified'});
   const detail=await(await party.page.request.get('/api/supplier/auctions/'+invitation.id)).json();
   await post(party.page,'supplier/auctions/'+invitation.id+'/respond',{command_id:randomUUID(),version:invitation.version,decision:'confirm',accept_terms:true,terms_digest:detail.terms_digest});
   invitations.push(invitation);
   await party.page.goto('/supplier/auctions');await party.page.getByRole('row').filter({hasText:auction.code}).getByRole('button',{name:'Review invitation',exact:true}).click();
  }
  // Only the device wall clock changes. Timers and authoritative server time keep running.
  await vendor.page.clock.setFixedTime(new Date('2040-01-01T00:00:00Z'));
  const room=vendor.page.getByRole('dialog');const room2=second.page.getByRole('dialog');
  await expect(room.getByText('Status: live',{exact:true})).toBeVisible({timeout:60000});
  const bidPath='**/api/supplier/auctions/'+invitations[0].id+'/bids';let serverAck:{accepted_at:string;accepted:boolean}|undefined;
  await vendor.page.route(bidPath,async route=>{const response=await route.fetch();serverAck=await response.json();await route.abort('connectionreset');});
  await room.getByLabel('Bidding cup lot · Net delivered lot total (INR)',{exact:true}).fill('9900.00');
  await room.getByRole('button',{name:'Submit bid',exact:true}).click();
  await expect.poll(()=>serverAck?.accepted).toBe(true);
  await expect(room.getByRole('button',{name:'Retry pending submission',exact:true})).toBeEnabled();
  await vendor.page.unroute(bidPath);await vendor.page.reload();
  await vendor.page.getByRole('row').filter({hasText:auction.code}).getByRole('button',{name:'Review invitation',exact:true}).click();
  await room.getByRole('button',{name:'Retry pending submission',exact:true}).click();
  await expect(room.getByRole('heading',{name:'Bid accepted',exact:true})).toBeVisible();
  await expect(room.getByRole('region',{name:'Own accepted bids',exact:true}).getByRole('row')).toHaveCount(2);
  const recovered=await(await vendor.page.request.get('/api/supplier/auctions/'+invitations[0].id+'/room')).json();expect(recovered.own_bid.accepted_at).toBe(serverAck?.accepted_at);
  await room2.getByLabel('Bidding cup lot · Net delivered lot total (INR)',{exact:true}).fill('9800.00');
  await room2.getByRole('button',{name:'Submit bid',exact:true}).click();await expect(room2.getByRole('heading',{name:'Bid accepted',exact:true})).toBeVisible();
  await expect(room.getByText(/Rank: 2/)).toBeVisible();
  const privateView=await(await vendor.page.request.get('/api/supplier/auctions/'+invitations[0].id+'/room')).json();expect(JSON.stringify(privateView)).not.toContain(supplier2.values.name);expect(JSON.stringify(privateView)).not.toContain(user2.email);
  await page.goto('/auctions');await page.getByRole('row').filter({hasText:auction.code}).getByRole('button',{name:'View auction',exact:true}).click();
  await expect(page.getByRole('region',{name:'Buyer auction offers',exact:true}).getByRole('row')).toHaveCount(3);
  await page.getByRole('button',{name:'Pause for technical interruption',exact:true}).click();let control=page.getByRole('dialog',{name:'Auction control: pause',exact:true});
  await control.getByLabel('Operational reason',{exact:true}).fill('Connectivity interruption reported by participating suppliers');await control.getByRole('button',{name:'Confirm pause',exact:true}).click();await expect(control).toHaveCount(0);
  await expect(room.getByText('Status: paused',{exact:true})).toBeVisible();await expect(room.getByRole('button',{name:'Submit bid',exact:true})).toBeDisabled();
  await page.screenshot({path:'artifacts/step26-buyer-console.png'});
  await page.getByRole('button',{name:'Resume bidding',exact:true}).click();control=page.getByRole('dialog',{name:'Auction control: resume',exact:true});
  await control.getByLabel('Operational reason',{exact:true}).fill('Connectivity restored and all qualified suppliers remain eligible');await control.getByRole('button',{name:'Confirm resume',exact:true}).click();await expect(control).toHaveCount(0);
  await expect(room.getByText('Status: live',{exact:true})).toBeVisible();
  await vendor.context.setOffline(true);await expect(room.getByText(/Connection interrupted or ranking stale/)).toBeVisible();await expect(room.getByRole('button',{name:'Submit bid',exact:true})).toBeDisabled();
  await vendor.context.setOffline(false);await expect(room.getByText(/Connected · rankings refresh/)).toBeVisible();
  await vendor.page.setViewportSize({width:390,height:844});expect(await vendor.page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);await vendor.page.screenshot({path:'artifacts/step26-supplier-room-narrow.png'});
  await page.getByRole('button',{name:'Cancel live round',exact:true}).click();control=page.getByRole('dialog',{name:'Auction control: cancel',exact:true});
  await control.getByLabel('Operational reason',{exact:true}).fill('Test sourcing demand withdrawn by authorized buyer');await control.getByRole('button',{name:'Confirm cancel',exact:true}).click();await expect(control).toHaveCount(0);
  await expect(room.getByText('Status: cancelled',{exact:true})).toBeVisible();await expect(room.getByRole('region',{name:'Own accepted bids',exact:true}).getByRole('row')).toHaveCount(2);
 }finally{await vendor.context.setOffline(false);await manager.context.close();await vendor.context.close();if(second)await second.context.close();}
});
