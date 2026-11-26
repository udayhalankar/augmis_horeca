import {randomUUID} from 'node:crypto';
import {test,expect} from '@playwright/test';
import {login,post} from './wms-fixtures';
import {chooseReference} from './reference-fixtures';
const pdf=Buffer.from('%PDF-1.4\nBrowser document-control test\n%%EOF');

test('linked document upload retains revisions and downloads the selected original file',async({page})=>{
 await login(page);const stamp=randomUUID().slice(0,8);const customer=await post(page,'masters/customers',{code:'DOC-C-'+stamp,name:'Document cafe '+stamp,legal_name:'Document cafe LLP'});
 await page.goto('/documents?entity=customer&id='+customer.id);await expect(page.getByRole('heading',{name:'Document centre',exact:true})).toBeVisible();await page.getByRole('button',{name:'Upload document',exact:true}).click();let dialog=page.getByRole('dialog');
 const title='Packaging agreement '+stamp;await dialog.getByLabel('Document title',{exact:true}).fill(title);await chooseReference(dialog,'Document category','Customer Agreement');
 await chooseReference(dialog,'Related record',customer.values.code,customer.id);await dialog.getByLabel('Document file',{exact:true}).setInputFiles({name:'agreement.pdf',mimeType:'application/pdf',buffer:pdf});await dialog.getByLabel('Expires on',{exact:true}).fill('2027-12-31');await dialog.getByLabel('Revision / change note',{exact:true}).fill('Initial signed agreement captured against the customer.');
 const upload=page.waitForResponse(r=>r.url().endsWith('/api/documents/upload')&&r.request().method()==='POST');await dialog.getByRole('button',{name:'Save document',exact:true}).click();expect((await upload).status()).toBe(200);await expect(dialog.getByRole('heading',{name:title,exact:true})).toBeVisible();await expect(dialog).toContainText('File versions');
 await dialog.getByRole('button',{name:'Upload new version',exact:true}).click();await dialog.getByLabel('Document file',{exact:true}).setInputFiles({name:'agreement-renewal.pdf',mimeType:'application/pdf',buffer:Buffer.concat([pdf,Buffer.from('\nRenewal')])});await dialog.getByLabel('Expires on',{exact:true}).fill('2028-12-31');await dialog.getByLabel('Revision / change note',{exact:true}).fill('Renewal retained without replacing the original.');
 const revised=page.waitForResponse(r=>r.url().endsWith('/versions')&&r.request().method()==='POST');await dialog.getByRole('button',{name:'Save document',exact:true}).click();expect((await revised).status()).toBe(200);await expect(dialog.getByRole('button',{name:'Download revision 2',exact:true})).toBeVisible();
 const download=page.waitForEvent('download');await dialog.getByRole('button',{name:'Download revision 1',exact:true}).click();const original=await download;expect(original.suggestedFilename()).toBe('agreement.pdf');expect(await original.failure()).toBeNull();await page.screenshot({path:'artifacts/step15-document-versions.png'});
});

test('supplier certificate expiry is shown in the common expiry view',async({page})=>{
 await login(page);const stamp=randomUUID().slice(0,8);const supplier=await post(page,'masters/suppliers',{code:'DOC-S-'+stamp,name:'Packaging supplier '+stamp,legal_name:'Packaging supplier LLP'});
 await page.goto('/documents');await page.getByRole('tab',{name:'Supplier certificates',exact:true}).click();await page.getByRole('button',{name:'Upload document',exact:true}).click();const dialog=page.getByRole('dialog');const title='Packaging compliance '+stamp;
 await dialog.getByLabel('Document title',{exact:true}).fill(title);await chooseReference(dialog,'Related record',supplier.values.code,supplier.id);await dialog.getByLabel('Document file',{exact:true}).setInputFiles({name:'certificate.pdf',mimeType:'application/pdf',buffer:pdf});
 const expiry=new Date(Date.now()+5*86400000).toISOString().slice(0,10);await dialog.getByLabel('Expires on',{exact:true}).fill(expiry);await dialog.getByLabel('Revision / change note',{exact:true}).fill('Sample certificate awaiting normal procurement verification.');await dialog.getByRole('button',{name:'Save document',exact:true}).click();await expect(dialog.getByRole('heading',{name:title,exact:true})).toBeVisible();await dialog.getByRole('button',{name:'Close dialog',exact:true}).click();
 await page.getByRole('tab',{name:'Expiry',exact:true}).click();await page.getByLabel('Search documents',{exact:true}).fill(title);await expect(page.getByRole('row').filter({hasText:title})).toContainText('expiring');
});

test('related record selection rejects unmatched text in the shared modal on a narrow screen',async({page})=>{
 await login(page);await page.setViewportSize({width:390,height:844});await page.goto('/documents');await page.getByRole('button',{name:'Upload document',exact:true}).click();const dialog=page.getByRole('dialog');await dialog.getByRole('combobox',{name:'Related record',exact:true}).fill('UnknownCustomer'+randomUUID());await expect(dialog.getByText(/No existing related record matches/)).toBeVisible();await page.screenshot({path:'artifacts/step15-documents-narrow.png'});await dialog.getByRole('button',{name:'Cancel',exact:true}).click();await expect(dialog).toHaveCount(0);
});
