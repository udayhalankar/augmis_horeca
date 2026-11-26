import {randomUUID} from 'node:crypto';
import {test,expect} from '@playwright/test';
import {login} from './wms-fixtures';

test('task modal creates assigned work, records completion and provides an in-app notification',async({page})=>{
 await login(page);await page.goto('/work');await expect(page.getByRole('heading',{name:'Tasks & Exceptions',exact:true})).toBeVisible();
 const title='Confirm receiving slot '+randomUUID();
 await page.getByRole('button',{name:'Create task',exact:true}).click();let dialog=page.getByRole('dialog');
 await dialog.getByLabel('Task title',{exact:true}).fill(title);await dialog.getByLabel('Task description',{exact:true}).fill('Coordinate the inbound appointment with the receiving supervisor.');
 const due=new Date(Date.now()+86400000);await dialog.getByLabel('Due date and time',{exact:true}).fill(due.toISOString().slice(0,16));
 await expect(dialog.getByRole('combobox',{name:'Assigned colleague',exact:true})).not.toHaveValue('Loading selected record…');
 const saved=page.waitForResponse(r=>r.url().endsWith('/api/work/tasks')&&r.request().method()==='POST');await dialog.getByRole('button',{name:'Save',exact:true}).click();expect((await saved).status()).toBe(200);await expect(dialog).toHaveCount(0);
 await page.getByLabel('Search tasks',{exact:true}).fill(title);await page.getByRole('row').filter({hasText:title}).getByRole('button',{name:'Open task',exact:true}).click();dialog=page.getByRole('dialog');
 await dialog.getByRole('button',{name:'complete',exact:true}).click();await dialog.getByLabel('Task note',{exact:true}).fill('Supplier and receiving supervisor confirmed the appointment.');await dialog.getByRole('button',{name:'Save',exact:true}).click();await expect(dialog).toContainText('completed');await expect(dialog).toContainText('Task history');await page.screenshot({path:'artifacts/step14-task-history.png'});
 await dialog.getByRole('button',{name:'Close dialog',exact:true}).click();
 await page.getByRole('tab',{name:'Notifications',exact:true}).click();const notice=page.getByRole('row').filter({hasText:title}).first();await expect(notice).toBeVisible();await notice.getByRole('button',{name:'Mark read',exact:true}).click();await expect(notice).not.toContainText('Unread ·');
});

test('task assignee uses one searchable input and blocks unmatched names on a narrow screen',async({page})=>{
 await login(page);await page.setViewportSize({width:390,height:844});await page.goto('/work');await page.getByRole('button',{name:'Create task',exact:true}).click();const dialog=page.getByRole('dialog');
 await dialog.getByRole('combobox',{name:'Assigned colleague',exact:true}).fill('UnknownPerson'+randomUUID());await expect(dialog.getByText(/No existing assigned colleague matches/)).toBeVisible();
 await expect(dialog.locator('select')).toHaveCount(1);await dialog.getByRole('button',{name:'Cancel',exact:true}).click();await expect(dialog).toHaveCount(0);
 await page.getByRole('tab',{name:'Exception centre',exact:true}).click();await expect(page.getByRole('heading',{name:'Exception centre',exact:true})).toBeVisible();await expect(page.getByRole('button',{name:'Create task',exact:true})).toHaveCount(0);await page.screenshot({path:'artifacts/step14-exceptions-narrow.png'});
});
