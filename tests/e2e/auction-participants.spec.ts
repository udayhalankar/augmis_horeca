import {randomUUID} from 'node:crypto';
import {test,expect} from '@playwright/test';
import {setup,account,post,origin} from './procurement-fixtures';
import {chooseReference} from './reference-fixtures';

test('buyer qualifies a designated supplier and supplier accepts revision terms and receives shared clarifications',async({page,browser})=>{
 test.setTimeout(180000);
 const data=await setup(page);
 const manager=await account(browser,data.users.procurement_manager.email);
 const vendor=await account(browser,data.users.supplier.email,true);
 try{
  const category=await post(page,'masters/product-categories',{code:'AUC-PC-'+data.stamp,name:'Food-contact cups '+data.stamp});
  const capability=await post(page,'masters/supplier-categories',{code:'AUC-SC-'+data.stamp,name:'Certified cup manufacturing '+data.stamp});
  for(const [resource,record,values] of [['products',data.product,{category_id:category.id}],['suppliers',data.supplier,{onboarding_status:'completed',supplied_category_ids:[capability.id]}]] as const){
   const r=await page.request.put(`/api/masters/${resource}/${record.id}`,{headers:{Origin:origin},data:{...record.values,...values}});expect(r.status(),await r.text()).toBe(200);
  }
  const demand=await post(page,'srm/requirements',{command_id:randomUUID(),product_id:data.product.id,warehouse_id:data.wh.id,quantity:12,needed_on:data.due});
  let pr=await post(page,'srm/requisitions',{command_id:randomUUID(),needed_on:data.due,lines:[{requirement_id:demand.id,quantity:12}]});
  pr=await post(page,`srm/documents/${pr.id}/submit`,{command_id:randomUUID(),version:pr.version});
  pr=await post(manager.page,`srm/documents/${pr.id}/review`,{command_id:randomUUID(),version:pr.version,decision:'approve',note:'Independent sourcing authorization'});
  const opens=new Date(Date.now()+48*3600000),closes=new Date(opens.getTime()+3600000);
  const owner=(await(await page.request.get('/api/auth/me')).json()).id;
  let auction=await post(page,'auctions',{command_id:randomUUID(),title:'Qualified cup sourcing '+data.stamp,owner_id:owner,source_id:pr.id,payment_term_id:data.term.id,required_on:data.due,opens_at:opens.toISOString(),closes_at:closes.toISOString(),minimum_reduction:'5',lots:[{name:'Certified cup lot',source_line_ids:pr.lines.map((l:{id:string})=>l.id),specifications:'Food-contact cups, approved size and thickness',starting_price:'10000'}]});
  auction=await post(page,`auctions/${auction.id}/submit`,{command_id:randomUUID(),version:auction.version});
  const requests=await(await manager.page.request.get('/api/approvals/requests?view=all&approval_type=auction_configuration')).json();
  const request=requests.items.find((r:{source_id:string;status:string})=>r.source_id===auction.id&&r.status==='pending');
  await post(manager.page,`approvals/requests/${request.id}/decision`,{command_id:randomUUID(),version:request.version,action:'approve',note:'Independent specification and terms approval'});
  auction=await(await page.request.get('/api/auctions/'+auction.id)).json();
  auction=await post(page,`auctions/${auction.id}/publish`,{command_id:randomUUID(),version:auction.version});
  await page.goto('/auctions');await page.getByRole('row').filter({hasText:auction.code}).getByRole('button',{name:'View auction',exact:true}).click();
  await page.getByRole('button',{name:'Invite supplier contact',exact:true}).click();
  let dialog=page.getByRole('dialog',{name:'Invite supplier contact',exact:true});
  await chooseReference(dialog,'Approved supplier',data.supplier.values.code,data.supplier.id);
  await chooseReference(dialog,'Designated supplier contact',data.users.supplier.email,data.users.supplier.id);
  const invited=page.waitForResponse(r=>r.url().endsWith('/participants')&&r.request().method()==='POST');
  await dialog.getByRole('button',{name:'Send invitation',exact:true}).click();expect((await invited).status()).toBe(200);
  await expect(dialog).toHaveCount(0);
  await vendor.page.goto('/supplier');await vendor.page.getByRole('link',{name:'My auction invitations',exact:true}).click();
  await vendor.page.getByRole('row').filter({hasText:auction.code}).getByRole('button',{name:'Review invitation',exact:true}).click();
  await expect(vendor.page.getByRole('button',{name:'Accept terms & confirm participation',exact:true})).toBeDisabled();
  await manager.page.goto('/auctions');await manager.page.getByRole('row').filter({hasText:auction.code}).getByRole('button',{name:'View auction',exact:true}).click();
  await manager.page.getByRole('button',{name:'Review qualification',exact:true}).click();
  dialog=manager.page.getByRole('dialog',{name:'Technical qualification · '+data.supplier.values.name,exact:true});
  await chooseReference(dialog,'Supplier capability for '+category.values.name,capability.values.name,capability.id);
  await dialog.getByLabel('Technical evidence and category mapping rationale',{exact:true}).fill('Manufacturing capability and food-contact certification verified for all cup specifications.');
  await dialog.getByRole('button',{name:'Save assessment',exact:true}).click();await expect(dialog).toHaveCount(0);
  await vendor.page.getByRole('button',{name:'Refresh invitation',exact:true}).click();
  await expect(vendor.page.getByRole('dialog')).toContainText('Technical: qualified');
  await vendor.page.getByLabel('Accept current auction terms',{exact:true}).check();
  await vendor.page.getByRole('button',{name:'Accept terms & confirm participation',exact:true}).click();
  await expect(vendor.page.getByRole('dialog')).toContainText('Participation: confirmed');
  await vendor.page.getByLabel('Pre-bid clarification question',{exact:true}).fill('Can the food-contact certificate accompany the delivery?');
  await vendor.page.getByRole('button',{name:'Submit clarification question',exact:true}).click();
  await expect(vendor.page.getByRole('dialog')).toContainText('Awaiting buyer response');
  await manager.page.getByRole('button',{name:'Refresh participants',exact:true}).click();
  await manager.page.getByRole('button',{name:'Publish shared clarification',exact:true}).click();
  dialog=manager.page.getByRole('dialog',{name:'Publish common clarification',exact:true});
  await dialog.getByLabel('Shared answer',{exact:true}).fill('Yes, include the approved current certificate with each delivery.');
  await dialog.getByRole('button',{name:'Publish answer to participants',exact:true}).click();await expect(dialog).toHaveCount(0);
  await vendor.page.getByRole('button',{name:'Refresh invitation',exact:true}).click();
  await expect(vendor.page.getByRole('dialog')).toContainText('Yes, include the approved current certificate');
  await vendor.page.setViewportSize({width:390,height:844});expect(await vendor.page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth+1)).toBe(true);
  await vendor.page.screenshot({path:'artifacts/step25-supplier-invitation-narrow.png'});
  expect((await vendor.page.request.get('/api/work/catalog')).status()).toBe(403);
  expect((await vendor.page.request.get('/api/auctions/'+auction.id+'/participants')).status()).toBe(403);
 }finally{await manager.context.close();await vendor.context.close();}
});
