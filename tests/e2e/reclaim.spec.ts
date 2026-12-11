import {test,expect,type Page,type Browser} from '@playwright/test';
import {login} from './wms-fixtures';

/* RECLAIM in the browser: setup, a family asking for Shraddh, a priest applying and being approved, responding, being chosen,
   contact details exchanged; a flagged request; the phone layout; and the wall between RECLAIM and NexaHORECA. */
test.describe.configure({mode:'serial'});
const stamp=String(Date.now());const PASSWORD='Browser-test-only!2026';const origin='http://127.0.0.1:3005';
const family={email:`family-${stamp}@example.com`,name:`Asha Deshpande ${stamp.slice(-5)}`};
const priest={email:`priest-${stamp}@example.com`,name:`Pandit Ravi Joshi ${stamp.slice(-5)}`};
const GIF=Buffer.from('R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7','base64');
let requestUrl='';

async function reclaimLogin(page:Page,email:string,password=PASSWORD){
 const ready=page.waitForResponse(r=>r.url().endsWith('/api/auth/me'));await page.goto('/reclaim-login');await ready;
 await page.getByLabel('Email').fill(email);await page.getByLabel('Password').fill(password);await page.getByRole('button',{name:'Sign in',exact:true}).click();
 await expect(page).toHaveURL(/\/reclaim-portal$/,{timeout:30000});
}
async function staffApi(browser:Browser){const page=await browser.newPage();await login(page);return page;}
async function setOpen(browser:Browser,open:boolean){
 const page=await staffApi(browser);const setup=await(await page.request.get('/api/reclaim/admin/setup')).json();
 const r=await page.request.put('/api/reclaim/admin/settings',{headers:{Origin:origin},data:{...setup.settings,is_open:open}});expect(r.status(),await r.text()).toBe(200);await page.close();
}
async function register(page:Page,who:{email:string;name:string},city='Nashik, Maharashtra',offer=false){
 const ready=page.waitForResponse(r=>r.url().includes('/api/reclaim/public/options'));await page.goto('/reclaim-register');await ready;
 await expect(page.getByRole('radio',{name:'As a person'})).toBeChecked();
 await page.getByLabel('Full name').fill(who.name);await page.getByRole('textbox',{name:/^Mobile number/}).fill('+91 98200 12345');
 await page.getByRole('combobox',{name:/^City/}).selectOption({label:city});await page.getByLabel('Address').fill('Flat 3, Gangapur Road, Nashik');await page.getByLabel('PIN code').fill('422013');
 await page.getByRole('textbox',{name:'Email',exact:true}).fill(who.email);await page.locator('input[autocomplete=new-password]').nth(0).fill(PASSWORD);await page.getByLabel('Password again').fill(PASSWORD);
 if(offer)await page.getByRole('checkbox',{name:/I also want to offer my services/}).check();
 await page.getByRole('checkbox',{name:/I will ask only/}).check();await page.getByRole('button',{name:'Create account'}).click();
 await expect(page).toHaveURL(offer?/\/reclaim-portal\/offer$/:/\/reclaim-portal$/,{timeout:30000});
}
async function uploadDoc(page:Page,label:string,name='doc.gif'){
 const row=page.locator('.rcl-docs li').filter({hasText:label});const chooser=page.waitForEvent('filechooser');await row.getByRole('button',{name:'Upload'}).click();
 await(await chooser).setFiles({name,mimeType:'image/gif',buffer:GIF});await expect(row.locator('.rcl-doc')).toHaveCount(1);
}

test.afterAll(async({browser})=>{await setOpen(browser,false);});   // other suites share this test database

test('registration is closed until staff open RECLAIM',async({page,browser})=>{test.setTimeout(120000);
 await setOpen(browser,false);await page.goto('/reclaim-register');await expect(page.getByText('RECLAIM is not taking registrations')).toBeVisible();
 await page.goto('/reclaim-login');await expect(page.getByRole('link',{name:'Create an account'})).toHaveAttribute('href','/reclaim-register');
});

test('staff open RECLAIM, switch on Shraddh and add a service of their own',async({page})=>{test.setTimeout(150000);await page.setViewportSize({width:1500,height:1000});
 await login(page);await page.goto('/reclaim');await expect(page.getByRole('heading',{name:'Setup',exact:true})).toBeVisible();
 await page.getByLabel(/Provider subscription/).fill('499');await page.getByRole('checkbox',{name:/RECLAIM is open/}).check();
 await page.getByRole('button',{name:'Save settings'}).click();await expect(page.getByRole('status')).toContainText('Settings saved');
 await page.getByRole('tab',{name:'Services'}).click();await expect(page.getByRole('heading',{name:/^Ancestral rites/})).toBeVisible();
 const shraddh=page.locator('article').filter({has:page.getByRole('heading',{name:'Shraddh',exact:true})});
 if(await shraddh.getByText('Off',{exact:true}).count()){await shraddh.getByRole('button',{name:'Edit Shraddh'}).click();await page.getByRole('checkbox',{name:'Offer this service'}).check();
  await page.getByRole('button',{name:'Save service'}).click();await expect(page.getByRole('status')).toContainText('Shraddh saved');}
 await page.screenshot({path:'artifacts/reclaim-services.png'});
 await page.getByRole('button',{name:'Add service'}).click();await page.getByLabel('Name').fill(`Tulsi vivah ${stamp}`);
 await page.getByLabel('Group').selectOption({label:'Home ceremonies'});await page.getByLabel(/How it is paid/).selectOption('subscription');
 await page.getByLabel('Description').fill('Tulsi vivah ceremony at your home, performed by a priest.');await page.getByLabel('Safety rules').fill('Only priests whose training RECLAIM has checked.');
 await page.getByRole('checkbox',{name:'Offer this service'}).uncheck();   // added switched off, so test runs do not pile up offered services
 await page.getByRole('button',{name:'Save service'}).click();await expect(page.getByRole('status')).toContainText('added');
 await expect(page.getByRole('heading',{name:`Tulsi vivah ${stamp}`})).toBeVisible();
});

test('a family registers and can ask straight away; a priest applies to offer services',async({page,browser})=>{test.setTimeout(180000);await page.setViewportSize({width:1280,height:1000});
 await register(page,family);await expect(page.getByRole('link',{name:/Ask for a service/})).toBeVisible();await page.screenshot({path:'artifacts/reclaim-home.png'});
 const priestPage=await browser.newPage();await priestPage.setViewportSize({width:1280,height:1000});await register(priestPage,priest,'Nashik, Maharashtra',true);   // chose to offer services while signing up
 await expect(priestPage.getByRole('heading',{name:'Offer your services'})).toBeVisible();
 await priestPage.getByRole('group',{name:'Ancestral rites'}).getByText('Shraddh',{exact:true}).click();
 await priestPage.getByRole('group',{name:'Cities where you work'}).getByText('Nashik').click();
 await priestPage.getByLabel('Your experience').fill('Twelve years performing Shraddh and Tarpan at Trimbakeshwar for visiting families.');
 await priestPage.getByLabel('Your training as a priest').fill('Trained at the Trimbakeshwar Veda Pathshala under Shastri Kulkarni.');
 await priestPage.getByRole('textbox',{name:/^PAN/}).fill('abcpj1234k');
 await uploadDoc(priestPage,'PAN card','pan.gif');await uploadDoc(priestPage,'Photo ID','id.gif');await uploadDoc(priestPage,'Qualification proof','certificate.gif');
 await priestPage.screenshot({path:'artifacts/reclaim-offer.png',fullPage:true});
 await priestPage.getByRole('button',{name:'Send application'}).click();await expect(priestPage.getByText('Application sent')).toBeVisible();
 expect((await priestPage.request.get('/api/reclaim/portal/work')).status()).toBe(403);await priestPage.close();
});

test('staff check the priest’s PAN and documents, approve, and record the subscription',async({page})=>{test.setTimeout(150000);await page.setViewportSize({width:1500,height:1000});
 await login(page);await page.goto('/reclaim/accounts');await expect(page.getByRole('heading',{name:'Accounts'})).toBeVisible();
 await page.getByPlaceholder(/Name, GSTIN/).fill(priest.name);await page.getByRole('button',{name:'Search',exact:true}).click();
 await expect(page.getByRole('row',{name:new RegExp(priest.name)})).toContainText('Application to check');await page.getByRole('link',{name:priest.name}).click();
 await expect(page.getByText('ending 234K')).toBeVisible();await page.getByRole('button',{name:'Show full PAN'}).click();await expect(page.getByText('ABCPJ1234K')).toBeVisible();
 await expect(page.locator('.rcl-docs li')).toHaveCount(3);
 await page.getByRole('button',{name:'PAN card'}).click();const viewer=page.getByRole('dialog');await expect(viewer.getByRole('img')).toBeVisible();   // opens in a window, not a download
 await expect(viewer.getByRole('link',{name:'Download'})).toBeVisible();await page.screenshot({path:'artifacts/reclaim-document-viewer.png'});await page.keyboard.press('Escape');await expect(viewer).toHaveCount(0);
 await page.getByRole('radio',{name:/Approve the application/}).check();await page.getByRole('button',{name:'Save decision'}).click();await expect(page.getByRole('status')).toContainText('Decision saved');
 await expect(page.getByText('Approved provider').first()).toBeVisible();
 await page.getByLabel('Payment reference').fill('UPI 4411 test');await page.getByRole('button',{name:'Record payment'}).click();await expect(page.getByText(/Paid until/)).toBeVisible();
 await expect(page.locator('.rcl-history')).toContainText('PAN viewed');await page.screenshot({path:'artifacts/reclaim-account-review.png'});
});

test('the approved priest adds a city at once, and a service in a new group after staff approve it',async({page,browser})=>{test.setTimeout(150000);await page.setViewportSize({width:1280,height:1000});
 await reclaimLogin(page,priest.email);await page.getByRole('link',{name:'Account'}).first().click();await expect(page.getByText(/You offer:/)).toContainText('Shraddh');
 await page.getByRole('button',{name:'Change services and cities'}).click();
 await page.getByRole('group',{name:'Cities where you work'}).getByText('Pune',{exact:true}).click();
 await page.getByRole('group',{name:'Business services'}).getByText('Business errands and inspections').click();
 await expect(page.getByText('Will be added after RECLAIM checks it')).toBeVisible();await page.screenshot({path:'artifacts/reclaim-change-services.png',fullPage:true});
 await page.getByRole('button',{name:'Save',exact:true}).click();await expect(page.getByRole('status')).toContainText('Business errands and inspections will be added once RECLAIM checks it');
 await expect(page.getByText(/in Nashik, Pune/)).toBeVisible();await expect(page.getByText(/Waiting for RECLAIM to check/)).toBeVisible();
 const staff=await staffApi(browser);await staff.setViewportSize({width:1500,height:1000});await staff.goto('/reclaim/accounts');
 await staff.getByPlaceholder(/Name, GSTIN/).fill(priest.name);await staff.getByRole('button',{name:'Search',exact:true}).click();await staff.getByRole('link',{name:priest.name}).click();
 await expect(staff.getByRole('heading',{name:'Wants to add services'})).toBeVisible();await staff.getByRole('button',{name:'Approve Business errands and inspections'}).click();
 await expect(staff.getByRole('status')).toContainText('Services added');await staff.close();
 await page.reload();await expect(page.getByText(/You offer:/)).toContainText('Business errands and inspections');await expect(page.getByText(/Waiting for RECLAIM/)).toHaveCount(0);
});

test('the family asks for Shraddh; the priest responds; the family chooses and contacts are exchanged',async({page,browser})=>{test.setTimeout(180000);await page.setViewportSize({width:1280,height:1000});
 await reclaimLogin(page,family.email);await page.getByRole('link',{name:/Ask for a service/}).first().click();
 await page.getByLabel('Service').selectOption({label:'Shraddh'});await expect(page.getByText(/You pay the provider directly/)).toBeVisible();
 await page.getByLabel('Short title').fill(`Shraddh for my father ${stamp.slice(-4)}`);
 await page.getByLabel('Details').fill('Shraddh for my late father on his death anniversary, with tarpan. Two family members will attend.');
 await page.getByRole('combobox',{name:'City'}).selectOption({label:'Nashik'});await page.getByLabel('Area or temple').fill('Trimbakeshwar');
 await page.getByLabel('Exact address').fill('Staying at Hotel Sai, Trimbak Road');await page.getByLabel('Your mobile number').fill('9820011122');
 await page.screenshot({path:'artifacts/reclaim-new-request.png',fullPage:true});
 await page.getByRole('button',{name:'Post request'}).click();await expect(page.getByText('Open: providers can respond')).toBeVisible();requestUrl=page.url();
 const p=await browser.newPage();await p.setViewportSize({width:1280,height:1000});await reclaimLogin(p,priest.email);await p.getByRole('link',{name:'Work'}).first().click();
 await expect(p.getByText(/Subscription paid until/)).toBeVisible();const card=p.getByRole('link',{name:new RegExp(`Shraddh for my father ${stamp.slice(-4)}`)});await card.click();
 await expect(p.getByText('Trimbakeshwar, Nashik')).toBeVisible();await expect(p.getByText('Hotel Sai')).toHaveCount(0);
 await p.getByLabel(/Your price/).fill('5100');await p.getByLabel('Message').fill('I will perform the full Shraddh with tarpan; samagri included, temple fee separate.');
 await p.getByRole('button',{name:'Send',exact:true}).click();await expect(p.getByText('Waiting for the requester')).toBeVisible();
 await page.reload();await expect(page.getByText('₹5,100')).toBeVisible();await page.getByRole('button',{name:`Choose ${priest.name}`}).click();await page.getByRole('button',{name:'Yes, choose'}).click();
 await expect(page.getByRole('heading',{name:`You chose ${priest.name}`})).toBeVisible();await expect(page.getByRole('link',{name:/9820012345/})).toBeVisible();
 await page.screenshot({path:'artifacts/reclaim-chosen.png',fullPage:true});
 await p.reload();await expect(p.getByRole('heading',{name:'You were chosen'})).toBeVisible();await expect(p.getByText('Staying at Hotel Sai, Trimbak Road')).toBeVisible();
 await expect(p.getByRole('link',{name:/9820011122/})).toBeVisible();await p.close();
 await page.getByRole('button',{name:'Mark as done'}).click();await expect(page.getByText('Done',{exact:true})).toBeVisible();
});

test('a flagged request waits for staff, who publish it',async({page,browser})=>{test.setTimeout(150000);
 await reclaimLogin(page,family.email);const services=(await(await page.request.get('/api/reclaim/portal/me')).json()).services;const cities=(await(await page.request.get('/api/reclaim/portal/me')).json()).cities;
 const r=await page.request.post('/api/reclaim/portal/requests',{headers:{Origin:origin},data:{service_id:services.find((s:{name:string})=>s.name==='Shraddh').id,city_id:cities.find((c:{name:string})=>c.name==='Nashik').id,
  title:`Shraddh with guaranteed results ${stamp.slice(-4)}`,details:'Please perform the shraddh with guaranteed results for the family next week.',locality:'Panchavati',address:'',contact_phone:'9820011122'}});
 const flagged=await r.json();expect(flagged.status).toBe('in_review');
 const staff=await staffApi(browser);await staff.setViewportSize({width:1500,height:1000});await staff.goto('/reclaim/cases');await expect(staff.getByRole('heading',{name:'Requests'})).toBeVisible();
 await staff.getByRole('link',{name:flagged.title}).click();await expect(staff.getByText(/Mentions “guarantee”/)).toBeVisible();
 await staff.getByRole('radio',{name:/Publish/}).check();await staff.getByRole('button',{name:'Save decision'}).click();await expect(staff.getByRole('status')).toContainText('Decision saved');
 await staff.screenshot({path:'artifacts/reclaim-case-review.png'});await staff.close();
 await page.goto(`/reclaim-portal/requests/${flagged.id}`);await expect(page.getByText('Open: providers can respond')).toBeVisible();
});

test('RECLAIM accounts stay out of NexaHORECA, and NexaHORECA users out of RECLAIM',async({page})=>{test.setTimeout(150000);
 await reclaimLogin(page,family.email);
 for(const url of ['/dashboard','/reclaim','/reclaim/accounts']){await page.goto(url);await expect(page).toHaveURL(/\/reclaim-portal$/,{timeout:30000});}
 for(const api of ['masters/products','admin/users','reclaim/admin/accounts','reclaim/admin/cases'])expect((await page.request.get(`/api/${api}`)).status(),api).toBe(403);
 await page.getByRole('button',{name:'Sign out'}).click();await expect(page).toHaveURL(/\/reclaim-login$/);
 const ready=page.waitForResponse(r=>r.url().endsWith('/api/auth/me'));await page.goto('/reclaim-login');await ready;
 await page.getByLabel('Email').fill('browser-sales@example.com');await page.getByLabel('Password').fill(PASSWORD);await page.getByRole('button',{name:'Sign in',exact:true}).click();
 await expect(page.getByRole('alert').filter({hasText:'not registered for RECLAIM'})).toBeVisible();
 await login(page,'browser-sales@example.com');expect((await page.request.get('/api/reclaim/admin/accounts')).status()).toBe(403);await expect(page.locator('a[href^="/reclaim"]')).toHaveCount(0);
});

test('RECLAIM works on a phone: bottom tabs, no sideways scrolling',async({page})=>{test.setTimeout(150000);await page.setViewportSize({width:375,height:800});
 await page.goto('/reclaim-register');await expect(page.getByLabel('Full name')).toBeVisible();
 expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(375);await page.screenshot({path:'artifacts/reclaim-register-phone.png',fullPage:true});
 await reclaimLogin(page,family.email);const bar=page.getByRole('navigation',{name:'RECLAIM'});
 const box=await bar.boundingBox();expect(box!.y+box!.height).toBeGreaterThan(760);                          // pinned to the bottom of the screen
 for(const tab of ['Home','Requests','Account'])await expect(bar.getByRole('link',{name:tab})).toBeVisible();
 expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(375);await page.screenshot({path:'artifacts/reclaim-phone.png'});
 await bar.getByRole('link',{name:'Requests'}).click();await expect(page.getByRole('heading',{name:'My requests'})).toBeVisible();await page.screenshot({path:'artifacts/reclaim-phone-requests.png'});
 await page.goto(requestUrl);await expect(page.getByRole('heading',{name:/Shraddh for my father/})).toBeVisible();expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(375);await page.screenshot({path:'artifacts/reclaim-phone-request.png',fullPage:true});
});

test('password reset: asking never reveals an account, and a staff-made link sets a new password once',async({page,browser})=>{test.setTimeout(180000);
 await page.goto('/reclaim-login');await page.getByRole('link',{name:'Forgot your password?'}).click();await expect(page).toHaveURL(/\/reset-password\?for=reclaim$/);
 await page.getByLabel('Email').fill(`nobody-${stamp}@example.com`);await page.getByRole('button',{name:'Send reset link'}).click();
 await expect(page.getByRole('status')).toContainText('If this email has an account');
 const staff=await staffApi(browser);await staff.goto('/reclaim/accounts');await staff.getByRole('tab',{name:/^All accounts/}).click();
 await staff.getByPlaceholder(/Name, GSTIN/).fill(family.name);await staff.getByRole('button',{name:'Search',exact:true}).click();await staff.getByRole('link',{name:family.name}).click();
 await staff.getByRole('button',{name:`Create password reset link for ${family.name}`}).click();const url=await staff.getByLabel('Password reset link').inputValue();await staff.close();
 const NEW='Tango@2027x';await page.goto(new URL(url).pathname+new URL(url).search);await expect(page.getByRole('heading',{name:'Set a new password'})).toBeVisible();
 await page.locator('input[autocomplete=new-password]').nth(0).fill(NEW);await page.getByLabel('New password again').fill(NEW);
 await page.getByRole('button',{name:'Set new password'}).click();await expect(page.getByRole('heading',{name:'Password changed'})).toBeVisible();
 await page.goto(new URL(url).pathname+new URL(url).search);await expect(page.getByText('This link has expired or was already used')).toBeVisible();
 const old=await page.request.post('/api/auth/login',{headers:{Origin:origin},data:{email:family.email,password:PASSWORD,client_name:'test'}});expect(old.status()).toBe(401);
 await reclaimLogin(page,family.email,NEW);
});
