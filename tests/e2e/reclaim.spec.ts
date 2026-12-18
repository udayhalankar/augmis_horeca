import {test,expect,type Page,type Browser} from '@playwright/test';
import {login} from './wms-fixtures';

/* RECLAIM in the browser: setup, a family asking for Shraddh, a priest applying and being approved, responding, being chosen,
   contact details exchanged; a flagged request; the phone layout; and the wall between RECLAIM and NexaHORECA. */
test.describe.configure({mode:'serial'});
// Chromium's built-in fake camera, so the live photo can be taken in tests.
test.use({permissions:['camera','geolocation'],geolocation:{latitude:19.9975,longitude:73.7898,accuracy:20},launchOptions:{args:['--use-fake-device-for-media-stream','--use-fake-ui-for-media-stream']}});
const stamp=String(Date.now());const PASSWORD='Browser-test-only!2026';const origin='http://127.0.0.1:3005';
// Each run uses new mobile numbers: a number can belong to one account only.
type Who={email:string;name:string;phone:string};
const family:Who={email:`family-${stamp}@example.com`,name:`Asha Deshpande ${stamp.slice(-5)}`,phone:`+971 50 ${stamp.slice(-7)}`};   // an NRI in Dubai
const priest:Who={email:`priest-${stamp}@example.com`,name:`Pandit Ravi Joshi ${stamp.slice(-5)}`,phone:`+91 9${stamp.slice(-9)}`};
const GIF=Buffer.from('R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7','base64');
let requestUrl='';

/** Mobile number, then the code. SMS is simulated in tests, so the page shows the code. */
async function enterCode(page:Page,phone:string){
 const ready=page.waitForResponse(r=>r.url().endsWith('/api/auth/me'));await page.goto('/reclaim-login');await ready;
 await page.getByLabel('Mobile number').fill(phone);await page.getByRole('button',{name:'Send code'}).click();
 const code=(await page.locator('.rcl-note strong').textContent())||'';expect(code).toMatch(/^\d{6}$/);
 await page.getByLabel('6-digit code').fill(code);await page.getByRole('button',{name:'Continue'}).click();
}
async function chooseCity(page:Page,name:string,label='Your city, town or village',title='Where do you live?'){   // the place sheet, like the service one
 await page.getByRole('button',{name:new RegExp(`^${label}`)}).click();const sheet=page.getByRole('dialog',{name:title});
 await sheet.getByPlaceholder(/Search/).fill(name);await sheet.getByRole('button',{name:new RegExp(`^${name}`)}).first().click();await expect(sheet).toHaveCount(0);
 await expect(page.getByRole('button',{name:new RegExp(`^${label} ${name}`)})).toBeVisible();
}
async function reclaimLogin(page:Page,who:Who){await enterCode(page,who.phone);await expect(page).toHaveURL(/\/reclaim-portal$/,{timeout:30000});}
async function emailLogin(page:Page,email:string,password:string){
 const ready=page.waitForResponse(r=>r.url().endsWith('/api/auth/me'));await page.goto('/reclaim-login');await ready;
 await page.getByRole('button',{name:'Sign in with email instead'}).click();
 await page.getByLabel('Email').fill(email);await page.getByLabel('Password').fill(password);await page.getByRole('button',{name:'Sign in',exact:true}).click();
}
async function staffApi(browser:Browser){const page=await browser.newPage();await login(page);return page;}
async function setOpen(browser:Browser,open:boolean){
 const page=await staffApi(browser);const got=await page.request.get('/api/reclaim/admin/setup');expect(got.status(),(await got.text()).slice(0,300)).toBe(200);const setup=await got.json();
 const r=await page.request.put('/api/reclaim/admin/settings',{headers:{Origin:origin},data:{...setup.settings,is_open:open}});expect(r.status(),await r.text()).toBe(200);await page.close();
}
async function choose(page:Page,label:string|RegExp,option:string){   // a choice sheet (in place of a dropdown), perhaps over a window such as the service editor
 const open=await page.getByRole('dialog').count();
 await page.getByRole('button',{name:typeof label==='string'?new RegExp(`^${label}`):label}).first().click();await expect(page.getByRole('dialog')).toHaveCount(open+1);const sheet=page.getByRole('dialog').last();
 await sheet.getByRole('button',{name:new RegExp(`^${option}`)}).first().click();await expect(page.getByRole('dialog')).toHaveCount(open);
}
async function pickPlace(page:Page,name:string){
 await page.getByRole('button',{name:/Places you serve/}).click();const sheet=page.getByRole('dialog',{name:'Places you serve'});
 await sheet.getByRole('searchbox').fill(name);await sheet.getByRole('button',{name:new RegExp(`^${name}\\b`)}).first().click();
 await sheet.getByRole('button',{name:/^Done/}).click();await expect(sheet).toHaveCount(0);
}
async function register(page:Page,who:Who,city='Nashik, Maharashtra',offer=false,abroad=false){
 await enterCode(page,who.phone);await expect(page).toHaveURL(/\/reclaim-register$/);   // a new number goes on to registration
 await expect(page.getByText(`+${who.phone.replace(/\D/g,'')}`,{exact:true})).toBeVisible();await expect(page.getByRole('radio',{name:'As a person'})).toBeChecked();
 await page.getByLabel('Full name').fill(who.name);
 if(abroad){await choose(page,'Country where you live','United Arab Emirates');
  await page.getByRole('textbox',{name:/^City/}).fill('Dubai');await page.getByLabel('Address').fill('Apartment 1204, Marina Heights, Dubai Marina');}
 else{const where=page.getByRole('button',{name:/^Your city, town or village/});await where.click();const sheet=page.getByRole('dialog',{name:'Where do you live?'});   // a post office area, found by its PIN
  await sheet.getByPlaceholder(/Search/).fill('400086');await sheet.getByRole('button',{name:/^Ghatkopar West/}).first().click();await expect(sheet).toHaveCount(0);
  await expect(page.getByRole('button',{name:/^Your city, town or village Ghatkopar West/})).toBeVisible();
  await chooseCity(page,city.split(',')[0]);await page.getByLabel('Address').fill('Flat 3, Gangapur Road, Nashik');await page.getByLabel('PIN code').fill('422013');}
 await page.getByRole('button',{name:'Open camera'}).click();await page.getByRole('button',{name:'Take photo'}).click();await expect(page.getByRole('img',{name:'Your live photo'})).toBeVisible();
 await page.getByRole('button',{name:'Share my location'}).click();await expect(page.getByText(/Location shared/)).toBeVisible();
 await page.getByLabel('Email for updates').fill(who.email);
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
 await setOpen(browser,false);await page.goto('/reclaim-register');await expect(page.getByText('SevaSutra is not taking registrations')).toBeVisible();
 await page.goto('/reclaim-login');await page.getByLabel('Mobile number').fill(priest.phone);await page.getByRole('button',{name:'Send code'}).click();
 await expect(page.locator('.error-box')).toContainText('SevaSutra is not taking registrations');
});

test('staff open RECLAIM, switch on Shraddh and add a service of their own',async({page})=>{test.setTimeout(150000);await page.setViewportSize({width:1500,height:1000});
 await login(page);await page.goto('/reclaim');await expect(page.getByRole('heading',{name:'Setup',exact:true})).toBeVisible();
 await page.getByLabel(/Provider subscription/).fill('500');await page.getByRole('checkbox',{name:/SevaSutra is open/}).check();
 await page.getByRole('button',{name:'Save settings'}).click();await expect(page.getByRole('status')).toContainText('Settings saved');
 await page.getByRole('tab',{name:'Services'}).click();await expect(page.getByRole('heading',{name:/^Pitru Seva/})).toBeVisible();
 const ancestral=page.locator('.rcl-row-group').filter({has:page.getByRole('heading',{name:/^Pitru Seva/})});   // one sliding row; More opens a window with every card
 await expect(ancestral.getByRole('button',{name:'Next Pitru Seva (Ancestral Rites)'})).toBeVisible();
 await ancestral.getByRole('button',{name:/^More/}).click();const every=page.getByRole('dialog',{name:'Pitru Seva (Ancestral Rites)'});
 const shraddh=every.locator('article').filter({has:page.getByRole('heading',{name:'Shraddh',exact:true})});
 if(await shraddh.getByText('Off',{exact:true}).count()){await shraddh.getByRole('button',{name:'Edit Shraddh'}).click();await page.getByRole('checkbox',{name:'Offer this service'}).check();
  await page.getByRole('button',{name:'Save service'}).click();await expect(page.getByRole('status')).toContainText('Shraddh saved');}
 else await every.getByRole('button',{name:'Close'}).click();
 await expect(page.getByRole('dialog')).toHaveCount(0);
 await page.screenshot({path:'artifacts/reclaim-services.png'});
 await page.getByRole('button',{name:'Add service'}).click();await expect(page.getByRole('dialog',{name:'Add a service'})).toBeVisible();await page.screenshot({path:'artifacts/reclaim-service-editor.png'});await page.getByRole('dialog',{name:'Add a service'}).getByLabel('Name',{exact:true}).fill(`Tulsi vivah ${stamp}`);
 await choose(page,'Group','Griha Seva');await choose(page,'How it is paid','Provider subscription');
 await page.getByLabel('Description').fill('Tulsi vivah ceremony at your home, performed by a priest.');await page.getByLabel('Safety rules').fill('Only priests whose training SevaSutra has checked.');
 await page.getByRole('checkbox',{name:'Offer this service'}).uncheck();   // added switched off, so test runs do not pile up offered services
 await page.getByRole('button',{name:'Save service'}).click();await expect(page.getByRole('status')).toContainText('added');
 await expect(page.getByRole('dialog',{name:'Add a service'})).toHaveCount(0);   // the editor window closes on save
 const home=page.locator('.rcl-row-group').filter({has:page.getByRole('heading',{name:/^Griha Seva/})});
 if(await home.getByRole('button',{name:/^More/}).count()){await home.getByRole('button',{name:/^More/}).click();
  await expect(page.getByRole('dialog',{name:'Griha Seva (Home Ceremonies)'}).getByRole('heading',{name:`Tulsi vivah ${stamp}`})).toBeVisible();await page.keyboard.press('Escape');}
 else await expect(home.getByRole('heading',{name:`Tulsi vivah ${stamp}`})).toBeVisible();
 await page.getByRole('tab',{name:'Offers'}).click();
 if(!await page.getByRole('cell',{name:'Launch: first 1000 providers free for a year'}).count()){
  await page.getByRole('button',{name:'Add offer'}).click();await page.getByLabel('Name').fill('Launch: first 1000 providers free for a year');
  await page.getByLabel('Free months').fill('12');await page.getByLabel(/For the first/).fill('1000');await page.getByRole('button',{name:'Save offer'}).click();
  await expect(page.getByRole('status')).toContainText('saved');}
 await expect(page.getByRole('row',{name:/Launch: first 1000 providers/})).toContainText('1 year');await page.screenshot({path:'artifacts/reclaim-offers.png'});
});

test('a family registers and can ask straight away; a priest applies to offer services',async({page,browser})=>{test.setTimeout(180000);await page.setViewportSize({width:1280,height:1000});
 await register(page,family,'',false,true);await expect(page.getByRole('link',{name:/Ask for a service/})).toBeVisible();   // an NRI in Dubaiawait page.screenshot({path:'artifacts/reclaim-home.png'});
 const priestPage=await browser.newPage();await priestPage.setViewportSize({width:1280,height:1000});await register(priestPage,priest,'Nashik, Maharashtra',true);   // chose to offer services while signing up
 await expect(priestPage.getByRole('heading',{name:'Offer your services'})).toBeVisible();
 await priestPage.getByRole('group',{name:'Pitru Seva (Ancestral Rites)'}).getByText('Shraddh',{exact:true}).click();
 await expect(priestPage.getByRole('button',{name:/Places you serve/})).toContainText('Nashik');   // the native place comes ticked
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
 await expect(page.locator('.rcl-docs li')).toHaveCount(4);   // live photo, PAN, photo ID, training
 await page.getByRole('button',{name:'Show photos'}).click();await expect(page.getByRole('img',{name:'Live photo'})).toBeVisible();await expect(page.getByRole('img',{name:'Photo ID'})).toBeVisible();
 await page.getByRole('button',{name:'PAN card'}).click();const viewer=page.getByRole('dialog');await expect(viewer.getByRole('img')).toBeVisible();   // opens in a window, not a download
 await expect(viewer.getByRole('link',{name:'Download'})).toBeVisible();await page.screenshot({path:'artifacts/reclaim-document-viewer.png'});await page.keyboard.press('Escape');await expect(viewer).toHaveCount(0);
 await page.getByRole('radio',{name:/Approve the application/}).check();await page.getByRole('button',{name:'Save decision'}).click();await expect(page.getByRole('status')).toContainText('Decision saved');
 await expect(page.getByText(/Offer: Launch: first 1000 providers/)).toBeVisible();   // a year free, applied on approval
 await expect(page.getByText('Approved provider').first()).toBeVisible();
 await page.getByLabel('Payment reference').fill('UPI 4411 test');await page.getByRole('button',{name:'Record payment'}).click();await expect(page.getByText(/Paid until/)).toBeVisible();
 await expect(page.locator('.rcl-history')).toContainText('PAN viewed');await page.screenshot({path:'artifacts/reclaim-account-review.png'});
});

test('the approved priest adds a city at once, and a service in a new group after staff approve it',async({page,browser})=>{test.setTimeout(150000);await page.setViewportSize({width:1280,height:1000});
 await reclaimLogin(page,priest);await page.getByRole('link',{name:'Account'}).first().click();await expect(page.getByText(/You offer:/)).toContainText('Shraddh');
 await page.getByRole('button',{name:'Change services and places'}).click();
 await pickPlace(page,'Pune');
 await page.getByRole('button',{name:/Places you serve/}).click();const serve=page.getByRole('dialog',{name:'Places you serve'});   // a temple, from the temple list
 await serve.getByRole('searchbox').fill('trimbakeshwar');await expect(serve.getByRole('button',{name:/^Trimbakeshwar Jyotirlinga/}).first()).toBeVisible();
 await page.screenshot({path:'artifacts/reclaim-temple-search.png'});await serve.getByRole('button',{name:/^Trimbakeshwar Jyotirlinga/}).first().click();
 await expect(serve.getByRole('button',{name:/^Done \(3 chosen\)/})).toBeVisible();await serve.getByRole('button',{name:/^Done/}).click();
 await page.getByRole('group',{name:'Vyapar Sahayata (Business Errands)'}).getByText('Business errands and inspections').click();
 await expect(page.getByText('Will be added after SevaSutra checks it')).toBeVisible();await page.screenshot({path:'artifacts/reclaim-change-services.png',fullPage:true});
 await page.getByRole('button',{name:'Save',exact:true}).click();await expect(page.getByRole('status')).toContainText('Business errands and inspections will be added once SevaSutra checks it');
 await expect(page.getByText(/, in (?=.*Nashik)(?=.*Pune)(?=.*Trimbakeshwar Jyotirlinga)/)).toBeVisible();   // in any orderawait expect(page.getByText(/Waiting for SevaSutra to check/)).toBeVisible();
 const staff=await staffApi(browser);await staff.setViewportSize({width:1500,height:1000});await staff.goto('/reclaim/accounts');
 await staff.getByPlaceholder(/Name, GSTIN/).fill(priest.name);await staff.getByRole('button',{name:'Search',exact:true}).click();await staff.getByRole('link',{name:priest.name}).click();
 await expect(staff.getByRole('heading',{name:'Profile and ratings'})).toBeVisible();await expect(staff.getByRole('heading',{name:'Wants to add services'})).toBeVisible();await staff.getByRole('button',{name:'Approve Business errands and inspections'}).click();
 await expect(staff.getByRole('status')).toContainText('Services added');await staff.close();
 await page.reload();await expect(page.getByText(/You offer:/)).toContainText('Business errands and inspections');await expect(page.getByText(/Waiting for SevaSutra/)).toHaveCount(0);
 // the map search (answers supplied here): a chosen place can be let go, and a place already listed is added to one's places, not suggested again
 const listed=(await (await page.request.get('/api/reclaim/portal/places')).json()).places.find((p:string[])=>p[1]==='Redi');expect(listed).toBeTruthy();
 await page.route('**/api/reclaim/portal/places/lookup**',r=>r.fulfill({json:{items:[
  {name:'Redi',kind:'area',type:'village',district:'Sindhudurg',state:'Maharashtra',latitude:15.744,longitude:73.67,map_ref:'N1',near_id:null,near:'Vengurla',near_km:5,listed:true,listed_id:listed[0],listed_name:'Redi (Vengurla)'},
  {name:'Redding',kind:'area',type:'village',district:'',state:'Arunachal Pradesh',latitude:27.5,longitude:93.5,map_ref:'N2',near_id:null,near:'Koloriang',near_km:57,listed:false,listed_id:null,listed_name:''}]}}));
 await page.getByLabel('Find it on the map').fill('redi');await page.getByRole('button',{name:'Search',exact:true}).click();
 const redding=page.getByRole('button',{name:/^Redding/});await redding.click();await expect(redding).toHaveAttribute('aria-pressed','true');
 await redding.click();await expect(redding).toHaveAttribute('aria-pressed','false');
 await page.screenshot({path:'artifacts/reclaim-map-search.png',fullPage:true});
 await page.getByRole('button',{name:/^Redi .*tap to add it to your places/}).click();await expect(page.getByText('Added Redi (Vengurla) to the places you serve.')).toBeVisible();
 await expect(page.getByText(/, in .*Redi \(Vengurla\)/)).toBeVisible();
});

test('the family asks for Shraddh; the priest responds; the family chooses and pays, contacts are exchanged; proof of completion is accepted',async({page,browser})=>{test.setTimeout(180000);await page.setViewportSize({width:1280,height:1000});
 await reclaimLogin(page,family);await page.getByRole('link',{name:/Ask for a service/}).first().click();await expect(page).toHaveURL(/\/requests\/new$/);
 await page.getByRole('button',{name:/^Service/}).click();const sheet=page.getByRole('dialog',{name:'Choose a service'});await sheet.getByPlaceholder(/Search/).fill('shraddh');await sheet.getByRole('button',{name:/^Shraddh/}).first().click();await expect(sheet).toHaveCount(0);await expect(page.getByRole('button',{name:/^Service Shraddh/})).toBeVisible();await expect(page.getByText(/You pay through SevaSutra when you choose a provider/)).toBeVisible();
 await page.getByLabel('Short title').fill(`Shraddh for my father ${stamp.slice(-4)}`);
 await page.getByLabel('Details').fill('Shraddh for my late father on his death anniversary, with tarpan. Two family members will attend.');
 await page.getByRole('button',{name:/^Where/}).click();const where=page.getByRole('dialog',{name:'Where is it needed?'});   // a temple from the temple list, covered by the priest's Nashik
 await where.getByPlaceholder(/Search/).fill('kalaram');await expect(where.getByText('Temples and places of worship')).toBeVisible();await page.screenshot({path:'artifacts/reclaim-request-temple.png'});
 await where.getByRole('button',{name:/^Kalaram Temple, Panchavati/}).first().click();await expect(where).toHaveCount(0);
 await expect(page.getByRole('button',{name:/^Where Kalaram Temple, Panchavati \(Nashik\)/})).toBeVisible();await expect(page.getByText('No checked provider works here yet')).toHaveCount(0);
 await chooseCity(page,'Nashik','Where','Where is it needed?');await page.getByLabel('Area or temple').fill('Trimbakeshwar');
 await page.getByLabel('Exact address').fill('Staying at Hotel Sai, Trimbak Road');
 await page.getByRole('spinbutton',{name:/Your budget/}).fill('5100');
 await page.screenshot({path:'artifacts/reclaim-new-request.png',fullPage:true});
 await page.getByRole('button',{name:'Post request'}).click();await expect(page.getByText('Open: providers can respond')).toBeVisible();requestUrl=page.url();
 const p=await browser.newPage();await p.setViewportSize({width:1280,height:1000});await reclaimLogin(p,priest);
 await expect(p.locator('.rcl-update').filter({hasText:`Shraddh for my father ${stamp.slice(-4)}`})).toContainText('New request: Shraddh in Nashik');await p.screenshot({path:'artifacts/reclaim-home-new-request.png'});
 await p.getByRole('link',{name:'Work'}).first().click();
 await expect(p.getByText(/Subscription paid until/)).toBeVisible();const card=p.getByRole('link',{name:new RegExp(`Shraddh for my father ${stamp.slice(-4)}`)});await card.click();
 await expect(p).toHaveURL(/\/reclaim-portal\/work\/[0-9a-f-]{36}$/);await expect(p.getByText('Trimbakeshwar, Nashik')).toBeVisible();await expect(p.getByText('Hotel Sai')).toHaveCount(0);
 await p.getByRole('button',{name:'Offer different terms'}).click();await p.getByRole('spinbutton',{name:/Your price/}).fill('5500');
 await expect(p.getByRole('group',{name:'Date you can do it'})).toHaveCount(0);await p.getByRole('button',{name:/^Date you can do it/}).click();   // the day strip opens when tapped
 await p.getByRole('group',{name:'Date you can do it'}).locator('.rcl-day:not(.is-any)').nth(3).click();
 await expect(p.getByRole('group',{name:'Date you can do it'})).toHaveCount(0);await expect(p.getByRole('button',{name:/^Date you can do it/})).not.toContainText('Same as asked');
 await p.screenshot({path:'artifacts/reclaim-offer-date.png'});
 await p.getByRole('group',{name:'Your price includes'}).getByText('Pooja samagri or materials').click();
 await p.getByRole('textbox',{name:/Short note/}).fill('Samagri included. Call me on 98200 12345');await p.getByRole('button',{name:'Send my terms'}).click();
 await expect(p.getByRole('alert').filter({hasText:'phone number'})).toBeVisible();await p.screenshot({path:'artifacts/reclaim-terms-refused.png'});   // contact details are refused
 await p.getByRole('button',{name:'Cancel'}).click();await p.getByRole('button',{name:'Accept at ₹5,100'}).click();await p.getByRole('button',{name:'Yes, accept'}).click();
 await expect(p.getByText('Waiting for the requester')).toBeVisible();await expect(p.getByText('Accepted as posted')).toBeVisible();
 await page.goto('/reclaim-portal/requests');const row=page.locator('.rcl-case-row').filter({hasText:`Shraddh for my father ${stamp.slice(-4)}`});
 await expect(row.getByRole('link',{name:'Responses received (1)'})).toBeVisible();
 await page.goto('/reclaim-portal');const update=page.locator('.rcl-update').filter({hasText:'1 response to your request'});
 await expect(update).toContainText('New');await expect(update).toContainText('Needs you');await page.screenshot({path:'artifacts/reclaim-home-responses.png'});
 await update.click();await expect(page).toHaveURL(/#responses$/);await expect(page.getByRole('heading',{name:'Responses (1)'})).toBeVisible();await expect(page.getByText('Accepts your budget and date')).toBeVisible();await page.getByRole('button',{name:`Choose ${priest.name}`}).click();await page.getByRole('button',{name:'Yes, choose'}).click();
 await expect(page.getByText(/Deposit ₹5,100 with SevaSutra so the work can go ahead/)).toBeVisible();await page.screenshot({path:'artifacts/reclaim-deposit.png',fullPage:true});   // nothing shared before the deposit
 await page.getByRole('button',{name:'Deposit ₹5,100'}).click();
 await expect(page.getByRole('heading',{name:`You chose ${priest.name}`})).toBeVisible();await expect(page.getByRole('link',{name:new RegExp(priest.phone.replace(/\D/g,'').slice(-10))})).toBeVisible();
 await expect(page.getByRole('heading',{name:/Payment · Held by SevaSutra/})).toBeVisible();await page.screenshot({path:'artifacts/reclaim-chosen.png',fullPage:true});
 await p.goto('/reclaim-portal');await p.locator('.rcl-update').filter({hasText:'You were chosen'}).click();await expect(p).toHaveURL(/\/reclaim-portal\/work\/[0-9a-f-]{36}$/);
 await expect(p.getByRole('heading',{name:'You were chosen'})).toBeVisible();await expect(p.getByText('Staying at Hotel Sai, Trimbak Road')).toBeVisible();
 const jobUrl=p.url();await p.goto('/reclaim-portal');await expect(p.getByRole('link',{name:/Ask for a service/}).first()).toBeVisible();await expect(p.getByText(/^(Updates|No new updates)/).first()).toBeVisible();
 await expect(p.locator('.rcl-update').filter({hasText:'You were chosen'})).toHaveCount(0);await p.goto(jobUrl);   // opened once, so Home no longer shows it
 await expect(p.getByRole('link',{name:new RegExp(family.phone.replace(/\D/g,'').slice(-7))})).toBeVisible();   // the number the family registered with
 await expect(p.getByRole('button',{name:'Mark job complete'})).toBeDisabled();
 await p.locator('input[type=file]').setInputFiles({name:'shraddh-done.gif',mimeType:'image/gif',buffer:GIF});await expect(p.locator('.rcl-files li')).toHaveCount(1);
 await expect(p.getByRole('button',{name:'Mark job complete'})).toBeDisabled();   // the service must be started first
 await p.getByRole('button',{name:'Start service'}).click();await expect(p.getByText(/Sharing your location with the requester/)).toBeVisible();
 await page.goto(requestUrl);await expect(page.getByRole('heading',{name:/^Where .* is$/})).toBeVisible();await expect(page.getByRole('link',{name:'Open map'})).toBeVisible();
 await p.getByRole('button',{name:'Mark job complete'}).click();await p.getByRole('button',{name:'Yes, it is done'}).click();
 await expect(p.locator('.rcl-note').filter({hasText:/The requester has until/})).toBeVisible();await p.screenshot({path:'artifacts/reclaim-proof-sent.png',fullPage:true});
 await page.goto('/reclaim-portal');await expect(page.locator('.rcl-update').filter({hasText:'Work completed: check the proof'})).toBeVisible();await page.screenshot({path:'artifacts/reclaim-home-proof.png'});
 await page.locator('.rcl-update').filter({hasText:'Work completed: check the proof'}).click();await expect(page).toHaveURL(/#proof$/);
 await expect(page.getByText('Completed: waiting for approval').first()).toBeVisible();await expect(page.getByRole('button',{name:'Accept completion'})).toBeDisabled();
 const saved=page.waitForEvent('download');await page.locator('.rcl-files').getByRole('button',{name:'Download'}).click();expect((await saved).suggestedFilename()).toMatch(/proof/);
 await expect(page.getByRole('button',{name:'Accept completion'})).toBeEnabled();await page.screenshot({path:'artifacts/reclaim-proof-received.png',fullPage:true});
 await page.getByRole('button',{name:'Accept completion'}).click();await page.getByRole('button',{name:'Yes, accept'}).click();
 await expect(page.getByText('The work was accepted.')).toBeVisible();await expect(page.getByRole('heading',{name:/Released to the provider/})).toBeVisible();
 await page.getByRole('radio',{name:'5 stars'}).click();await page.getByLabel(/^Comment/).fill('Calm and careful; explained every step of the Shraddh.');
 await page.getByRole('button',{name:'Send rating'}).click();await expect(page.getByRole('heading',{name:'Your rating'})).toBeVisible();await page.screenshot({path:'artifacts/reclaim-rated.png',fullPage:true});
 await p.reload();await expect(p.getByText(/Released to you/)).toBeVisible();await expect(p.getByRole('heading',{name:"The requester's rating"})).toBeVisible();await expect(p.getByText(/Calm and careful/)).toBeVisible();await p.close();
 const staff=await staffApi(browser);await staff.setViewportSize({width:1500,height:1000});await staff.goto('/reclaim/disputes');
 await expect(staff.getByRole('heading',{name:'Disputes'})).toBeVisible();await expect(staff.getByText(/No dispute is waiting|RECLAIM Arbitrator role/).first()).toBeVisible();await staff.close();
});

test('family care asks for the kind of place, start and end times, the person\'s age and needs, and the attendant preferred',async({page,browser})=>{test.setTimeout(150000);await page.setViewportSize({width:420,height:900});
 const staff=await staffApi(browser);const setup=await(await staff.request.get('/api/reclaim/admin/setup')).json();const s=setup.services.find((x:{code:string})=>x.code==='elder-escort');
 const turn=async(on:boolean)=>{const now=(await(await staff.request.get('/api/reclaim/admin/setup')).json()).services.find((x:{code:string})=>x.code==='elder-escort');
  const r=await staff.request.put(`/api/reclaim/admin/services/${s.id}`,{headers:{Origin:origin},data:{...Object.fromEntries(['name','description','rules','category','model','version'].map(k=>[k,now[k]])),is_active:on}});expect(r.status(),await r.text()).toBe(200);};
 await turn(true);
 try{
  await reclaimLogin(page,family);   // Home links to the places with providers, on a page of their own; a request can start from one
  await page.getByRole('link',{name:/See places with providers/}).click();await expect(page).toHaveURL(/\/reclaim-portal\/places$/);
  await expect(page.getByRole('heading',{name:'Maharashtra'})).toBeVisible();await page.getByRole('searchbox',{name:'Search places'}).fill('nashik');
  const nashik=page.locator('.rcl-served li').filter({has:page.getByText('Nashik',{exact:true})}).first();await expect(nashik).toContainText('Shraddh');
  await page.screenshot({path:'artifacts/reclaim-places-with-providers.png',fullPage:true});
  await nashik.getByRole('link',{name:'Ask here'}).click();await expect(page.getByRole('button',{name:/^Where Nashik/})).toBeVisible();
  // the Blue theme: services as simple rows that open; a service starts a request
  await page.goto('/reclaim-portal/account');await page.locator('.rcl-themes label').filter({hasText:'Blue'}).click();await expect(page.getByRole('radio',{name:'Blue'})).toBeChecked();await page.goto('/reclaim-portal');
  const pitru=page.getByRole('button',{name:/Pitru Seva/});await expect(pitru).toHaveAttribute('aria-expanded','false');await pitru.click();
  await expect(pitru).toHaveAttribute('aria-expanded','true');await page.screenshot({path:'artifacts/reclaim-theme-blue.png',fullPage:true});
  await page.locator('.rcl-cat-services').getByRole('link',{name:/^Shraddh/}).click();await expect(page).toHaveURL(/\/requests\/new\?service=/);
  await expect(page.getByRole('button',{name:/^Service Shraddh/})).toBeVisible();
  // other services ask for a date alone, opened when tapped
  await expect(page.getByRole('group',{name:'Preferred date'})).toHaveCount(0);await page.getByRole('button',{name:/^Preferred date/}).click();
  await page.getByRole('group',{name:'Preferred date'}).locator('.rcl-day:not(.is-any)').nth(5).click();
  await expect(page.getByRole('group',{name:'Preferred date'})).toHaveCount(0);await expect(page.getByRole('button',{name:/^Preferred date \w{3}, \d+ \w{3}/})).toBeVisible();
  await page.getByRole('button',{name:/^Preferred date/}).click();await page.screenshot({path:'artifacts/reclaim-preferred-date.png'});
  await page.getByRole('group',{name:'Preferred date'}).getByRole('button',{name:/Any date/}).click();await expect(page.getByRole('button',{name:/^Preferred date Any date/})).toBeVisible();
  await page.goto('/reclaim-portal/requests/new');
  await page.getByRole('button',{name:/^Service/}).click();const sheet=page.getByRole('dialog',{name:'Choose a service'});await sheet.getByPlaceholder(/Search/).fill('accompany');await sheet.getByRole('button',{name:/^Accompany an elder/}).first().click();await expect(sheet).toHaveCount(0);
  await expect(page.getByLabel('Area or temple')).toHaveCount(0);
  await expect(page.getByRole('radiogroup',{name:'Kind of place'})).toHaveCount(0);   // closed until tapped
  await page.getByRole('button',{name:/^Kind of place/}).click();await page.screenshot({path:'artifacts/reclaim-family-care-place.png'});
  await page.getByRole('radiogroup',{name:'Kind of place'}).getByRole('radio',{name:'Hospital or clinic'}).click();
  await expect(page.getByRole('radiogroup',{name:'Kind of place'})).toHaveCount(0);await expect(page.getByRole('button',{name:/^Kind of place Hospital or clinic/})).toBeVisible();
  await expect(page.getByPlaceholder('e.g. Ruby Hall Clinic, Sassoon Road')).toBeVisible();await page.getByLabel('Area, or the hospital, temple or office').fill('Ruby Hall Clinic, Sassoon Road');
  await expect(page.getByRole('group',{name:'Day care starts'})).toHaveCount(0);
  await page.getByRole('button',{name:/^Care starts/}).click();await page.getByRole('group',{name:'Day care starts'}).locator('.rcl-day').nth(10).click();
  await page.getByRole('button',{name:/^Care starts/}).scrollIntoViewIfNeeded();await page.screenshot({path:'artifacts/reclaim-family-care-start.png'});
  await page.getByRole('group',{name:'Time care starts'}).getByRole('button',{name:'9:00 am'}).click();
  await expect(page.getByRole('group',{name:'Day care starts'})).toHaveCount(0);await expect(page.getByRole('button',{name:/^Care starts .*9:00 am/})).toBeVisible();
  await page.getByRole('button',{name:/^Care ends/}).click();await expect(page.getByRole('group',{name:'Day care ends'}).locator('.rcl-day.is-on')).toHaveCount(1);   // the start day to begin with
  await page.getByRole('group',{name:'Time care ends'}).getByRole('button',{name:'3:30 pm'}).click();
  await expect(page.getByRole('group',{name:'Day care ends'})).toHaveCount(0);await expect(page.getByRole('status').filter({hasText:'6.5 hours'})).toBeVisible();
  const needs=page.getByRole('group',{name:'Special needs'});await needs.getByText('Uses a wheelchair').click();await needs.getByText('Hard of hearing or deaf').click();
  await expect(needs.getByRole('checkbox',{name:'Uses a wheelchair'})).toBeChecked();
  await page.getByLabel(/Other needs/).fill('Speaks only Marathi; takes medicine at 2 pm.');
  await page.getByRole('spinbutton',{name:'Age of the person'}).fill('78');
  const attendant=page.getByRole('radiogroup',{name:'Attendant you would prefer'});await expect(attendant.getByRole('radio',{name:'No preference'})).toHaveAttribute('aria-checked','true');
  await attendant.getByRole('radio',{name:'A woman'}).click();await expect(attendant.getByRole('radio',{name:'A woman'})).toHaveAttribute('aria-checked','true');
  await expect(page.getByText(/police verification checked by SevaSutra/)).toBeVisible();
  await page.screenshot({path:'artifacts/reclaim-family-care-form.png',fullPage:true});
 }finally{await turn(false);await staff.close();}
});

test('a flagged request waits for staff, who publish it',async({page,browser})=>{test.setTimeout(150000);
 await reclaimLogin(page,family);const services=(await(await page.request.get('/api/reclaim/portal/me')).json()).services;const list=await(await page.request.get('/api/reclaim/portal/places')).json();
 const r=await page.request.post('/api/reclaim/portal/requests',{headers:{Origin:origin},data:{service_id:services.find((s:{name:string})=>s.name==='Shraddh').id,city_id:list.places.find((p:[string,string,string,string,number])=>p[1]==='Nashik'&&list.states[p[4]]==='Maharashtra')[0],
  title:`Shraddh with guaranteed results ${stamp.slice(-4)}`,details:'Please perform the shraddh with guaranteed results for the family next week.',locality:'Panchavati',address:'',budget:'3100'}});
 const flagged=await r.json();expect(flagged.status).toBe('in_review');
 const staff=await staffApi(browser);await staff.setViewportSize({width:1500,height:1000});await staff.goto('/reclaim/cases');await expect(staff.getByRole('heading',{name:'Requests'})).toBeVisible();
 await staff.getByRole('link',{name:flagged.title}).click();await expect(staff.getByText(/Mentions “guarantee”/)).toBeVisible();
 await staff.getByRole('radio',{name:/Publish/}).check();await staff.getByRole('button',{name:'Save decision'}).click();await expect(staff.getByRole('status')).toContainText('Decision saved');
 await staff.screenshot({path:'artifacts/reclaim-case-review.png'});await staff.close();
 await page.goto(`/reclaim-portal/requests/${flagged.id}`);await expect(page.getByText('Open: providers can respond')).toBeVisible();
 await page.getByRole('button',{name:'Cancel request'}).click();await page.getByRole('button',{name:'Yes, cancel'}).click();   // nobody chosen yet, so it can be cancelled
 await expect(page.getByRole('button',{name:'Cancel request'})).toHaveCount(0);await expect(page.getByRole('button',{name:'Remove from my list'})).toBeVisible();
 await page.goto('/reclaim-portal/requests');const card=page.locator('.rcl-case-row').filter({hasText:flagged.title});await expect(card).toContainText('Cancelled');
 await card.getByRole('button',{name:`Remove ${flagged.title}`}).click();await page.screenshot({path:'artifacts/reclaim-remove.png'});await card.getByRole('button',{name:'Yes, remove'}).click();
 await expect(page.locator('.rcl-case-row').filter({hasText:flagged.title})).toHaveCount(0);
 await page.reload();await expect(page.getByRole('heading',{name:'My requests'})).toBeVisible();await expect(page.getByText(flagged.title)).toHaveCount(0);   // gone for good
});

test('RECLAIM accounts stay out of NexaHORECA, and NexaHORECA users out of RECLAIM',async({page})=>{test.setTimeout(150000);
 await reclaimLogin(page,family);
 for(const url of ['/dashboard','/reclaim','/reclaim/accounts']){await page.goto(url);await expect(page).toHaveURL(/\/reclaim-portal$/,{timeout:30000});}
 for(const api of ['masters/products','admin/users','reclaim/admin/accounts','reclaim/admin/cases'])expect((await page.request.get(`/api/${api}`)).status(),api).toBe(403);
 await page.getByRole('button',{name:'Sign out'}).click();await expect(page).toHaveURL(/\/reclaim-login$/);
 const ready=page.waitForResponse(r=>r.url().endsWith('/api/auth/me'));await page.goto('/reclaim-login');await ready;
 await page.getByRole('button',{name:'Sign in with email instead'}).click();
 await page.getByLabel('Email').fill('browser-sales@example.com');await page.getByLabel('Password').fill(PASSWORD);await page.getByRole('button',{name:'Sign in',exact:true}).click();
 await expect(page.getByRole('alert').filter({hasText:'not registered for SevaSutra'})).toBeVisible();
 await login(page,'browser-sales@example.com');expect((await page.request.get('/api/reclaim/admin/accounts')).status()).toBe(403);await expect(page.locator('a[href^="/reclaim"]')).toHaveCount(0);
});

test('RECLAIM works on a phone: a menu behind the menu button, no sideways scrolling',async({page})=>{test.setTimeout(150000);await page.setViewportSize({width:375,height:800});
 await page.goto('/reclaim-login');await expect(page.getByLabel('Mobile number')).toBeVisible();
 expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(375);await page.screenshot({path:'artifacts/reclaim-login-phone.png',fullPage:true});
 await reclaimLogin(page,family);await expect(page.getByText(/Welcome, Asha/)).toBeVisible();const bar=page.getByRole('navigation',{name:'SevaSutra'});await expect(bar).toBeVisible();for(const item of ['Home','My requests','Offer services','Account'])await expect(bar.getByRole('link',{name:item})).toBeVisible();
 expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(375);await page.screenshot({path:'artifacts/reclaim-phone.png',fullPage:true});
 await page.getByRole('button',{name:'Open the menu'}).click();const menu=page.getByRole('dialog',{name:'Menu'});
 for(const item of ['Home','My requests','Offer services','Account'])await expect(menu.getByRole('link',{name:item})).toBeVisible();
 await expect(menu.getByRole('button',{name:'Sign out'})).toBeVisible();await page.waitForTimeout(400);await page.screenshot({path:'artifacts/reclaim-phone-menu.png'});
 await page.keyboard.press('Escape');await expect(menu).toBeHidden();
 await page.getByRole('button',{name:'Open the menu'}).click();await menu.getByRole('link',{name:'My requests'}).click();
 await expect(page.getByRole('heading',{name:'My requests'})).toBeVisible();await expect(menu).toBeHidden();await page.screenshot({path:'artifacts/reclaim-phone-requests.png'});
 await page.goto('/reclaim-portal');await page.locator('a.rcl-service').filter({hasText:'Shraddh'}).first().click();
 await expect(page).toHaveURL(/requests\/new\?service=/);await expect(page.getByRole('button',{name:/^Service Shraddh/})).toBeVisible();await expect(page.getByText(/Shraddh rites/)).toBeVisible();   // the service is chosen already
 await page.goto(requestUrl);await expect(page.getByRole('heading',{name:/Shraddh for my father/})).toBeVisible();expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(375);await page.screenshot({path:'artifacts/reclaim-phone-request.png',fullPage:true});
});

test('password reset: asking never reveals an account, and a staff-made link sets a new password once',async({page,browser})=>{test.setTimeout(180000);
 await page.goto('/reclaim-login');await page.getByRole('button',{name:'Sign in with email instead'}).click();await page.getByRole('link',{name:'Forgot your password?'}).click();await expect(page).toHaveURL(/\/reset-password\?for=reclaim$/);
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
 await emailLogin(page,family.email,NEW);await expect(page).toHaveURL(/\/reclaim-portal$/,{timeout:30000});   // with an email added, email sign-in works too
});
