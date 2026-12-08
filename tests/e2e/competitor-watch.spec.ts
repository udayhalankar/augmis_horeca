import {test,expect} from '@playwright/test';
import {login} from './wms-fixtures';
const dir='artifacts/';
test('competitor watch: add a site, confirm terms, queue a run',async({page})=>{test.setTimeout(120000);await page.setViewportSize({width:1500,height:950});await login(page);
 await page.goto('/admin/agents/competitor-watch');await expect(page.getByRole('heading',{name:'Competitor watch',exact:true})).toBeVisible();
 await expect(page.getByText('AI is not connected yet.')).toBeVisible();
 await page.screenshot({path:dir+'cw-prices.png'});
 await page.getByRole('tab',{name:'Sites & runs'}).click();await page.getByRole('button',{name:'Add competitor site'}).click();
 const stamp=Date.now();await page.getByLabel('Name',{exact:true}).fill(`Rival ${stamp}`);await page.getByLabel('Site address').fill(`https://rival-${stamp}.example.invalid`);
 await page.getByRole('combobox',{name:'Schedule'}).selectOption('manual');
 await page.getByRole('button',{name:'Save site'}).click();await expect(page.getByRole('status')).toHaveText('Site saved.');
 const card=page.locator('.cw-site').filter({hasText:`Rival ${stamp}`});await expect(card.getByText("Confirm the site's terms before it can run.")).toBeVisible();await expect(card.getByRole('button',{name:'Run now'})).toBeDisabled();
 await card.getByRole('button',{name:'Edit'}).click();await page.getByRole('checkbox',{name:/terms of use/}).check();await page.getByRole('button',{name:'Save site'}).click();
 await card.getByRole('button',{name:'Run now'}).click();await expect(page.getByRole('status')).toContainText('Run queued');
 await page.screenshot({path:dir+'cw-sites.png'});
 await card.getByRole('button',{name:'Stop run'}).click();await expect(page.getByRole('status')).toHaveText('Run cancelled.');await expect(card.getByRole('button',{name:'Run now'})).toBeEnabled();
 page.once('dialog',d=>void d.accept());await card.getByRole('button',{name:'Remove'}).click();await expect(page.getByRole('status')).toHaveText(`Rival ${stamp} removed.`);await expect(card).toHaveCount(0);
});

test('competitor watch: manual-only competitor, add, update and import prices',async({page})=>{test.setTimeout(120000);await page.setViewportSize({width:1500,height:950});await login(page);
 await page.goto('/admin/agents/competitor-watch');await page.getByRole('tab',{name:'Sites & runs'}).click();await page.getByRole('button',{name:'Add competitor site'}).click();
 const stamp=Date.now();await page.getByLabel('Name',{exact:true}).fill(`Manual rival ${stamp}`);await page.getByLabel('Site address').fill(`https://manual-${stamp}.example.invalid`);
 await page.getByRole('radio',{name:/Manual only/}).check();await expect(page.getByRole('checkbox',{name:/terms of use/})).toHaveCount(0);
 await page.getByRole('button',{name:'Save site'}).click();const card=page.locator('.cw-site').filter({hasText:`Manual rival ${stamp}`});await expect(card.getByText('Manual only')).toBeVisible();
 await card.getByRole('button',{name:'Add prices'}).click();await expect(page.getByRole('heading',{name:'Add a competitor price'})).toBeVisible();
 await page.getByLabel('Product name').fill(`Kagome Ketchup ${stamp}`);await page.getByLabel('Price (₹)').fill('210');const saved=page.waitForResponse(r=>r.url().endsWith('/api/competitor-watch/prices')&&r.request().method()==='POST');await page.getByRole('button',{name:'Save price'}).click();expect((await saved).status()).toBe(200);
 await expect(page.getByRole('status')).toHaveText(`Added Kagome Ketchup ${stamp}.`);
 const row=page.locator('tr').filter({hasText:`Kagome Ketchup ${stamp}`});await expect(row.getByText('Manual',{exact:true})).toBeVisible();
 await row.getByRole('button',{name:'Update'}).click();await row.getByLabel(/New price for/).fill('199');await row.getByRole('button',{name:'Save'}).click();
 await expect(page.locator('tr').filter({hasText:`Kagome Ketchup ${stamp}`})).toContainText('5.2%');
 await page.getByRole('button',{name:'Import CSV'}).click();await page.getByRole('combobox',{name:'Competitor'}).selectOption({label:`Manual rival ${stamp} (manual)`});
 await page.getByLabel('CSV file').setInputFiles({name:'prices.csv',mimeType:'text/csv',buffer:Buffer.from(`name,pack_size,price,availability
"Pasta Sauce, Kagome ${stamp}",500 g,180,in_stock
`)});
 await expect(page.getByText('1 row ready from prices.csv')).toBeVisible();await page.getByRole('button',{name:'Import prices'}).click();
 await expect(page.getByRole('status')).toContainText('1 added');await expect(page.locator('tr').filter({hasText:`Pasta Sauce, Kagome ${stamp}`})).toBeVisible();
 await page.screenshot({path:'artifacts/cw-manual.png'});
});

test('AI agents live under Administration and the old address redirects',async({page})=>{test.setTimeout(90000);await page.setViewportSize({width:1500,height:950});await login(page);
 await page.goto('/dashboard');await page.getByRole('link',{name:'AI agents',exact:true}).click();await expect(page).toHaveURL(/\/admin\/agents$/);
 await expect(page.getByRole('heading',{name:'AI agents',exact:true})).toBeVisible();await expect(page.locator('.nx-crumb-group')).toHaveText(/Admin/);
 await expect(page.getByText('Planned')).toHaveCount(2);await page.screenshot({path:'artifacts/agents-hub.png'});
 await page.getByRole('link',{name:'Open competitor watch'}).click();await expect(page.getByRole('heading',{name:'Competitor watch',exact:true})).toBeVisible();
 await page.goto('/commerce/competitor-watch');await expect(page).toHaveURL(/\/admin\/agents\/competitor-watch$/);
});
