import {test, expect} from '@playwright/test';
import {login} from './procurement-fixtures';

test('shared components preserve label alignment, keyboard tabs and mobile overflow', async ({page}) => {
  test.setTimeout(90000);
  await login(page);
  await page.goto('/design-system');
  const forms = page.getByRole('tab', {name:'Forms', exact:true});
  await expect(forms).toHaveAttribute('aria-selected', 'true');
  const label = page.locator('.ui-field-label').filter({hasText:'Business name'});
  const geometry = await label.evaluate(element => {
    const text = element.querySelector('.ui-label-text')!.getBoundingClientRect();
    const marker = element.querySelector('.ui-required')!.getBoundingClientRect();
    return {textTop:text.top, markerTop:marker.top};
  });
  expect(Math.abs(geometry.textTop - geometry.markerTop)).toBeLessThan(2);
  await expect(page.getByLabel('Business name', {exact:true})).toHaveAttribute('required', '');
  await forms.focus();
  await page.keyboard.press('ArrowRight');
  await expect(page.getByRole('tab', {name:'Tables', exact:true})).toBeFocused();
  await expect(page.getByRole('tabpanel')).toHaveAccessibleName('Tables');
  await expect(page.getByRole('region', {name:'Example records', exact:true}).getByRole('table')).toBeVisible();
  await page.keyboard.press('End');
  await expect(page.getByRole('tab', {name:'Buttons & states', exact:true})).toHaveAttribute('aria-selected','true');
  await page.keyboard.press('Home');
  await expect(forms).toBeFocused();
  await page.setViewportSize({width:390,height:844});
  for(const route of ['/design-system','/procurement','/commerce']) {
    await page.goto(route);
    await expect(page.getByRole('tablist')).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  }
  await page.goto('/onboarding');
  await page.getByRole('button',{name:'Registration settings',exact:true}).click();
  await expect(page.getByRole('form',{name:'Registration settings'}).locator('.ui-required').first()).toBeVisible();
  await page.screenshot({path:'artifacts/design-system-mobile-registration.png',fullPage:true});
});

test('procurement tables expose only their own creation action and open a contained modal', async ({page}) => {
  // RFQs and supplier quotations open as full pages (with document upload); award recommendation stays a contained modal.
  test.setTimeout(90000);
  await login(page);
  await page.goto('/procurement');
  await page.getByRole('tab',{name:'Awards',exact:true}).click();
  const create=page.locator('.ui-table-actions').getByRole('button',{name:'Recommend award',exact:true});
  await expect(create).toBeVisible();
  await expect(page.getByRole('button',{name:'Manual purchase requirement',exact:true})).toHaveCount(0);
  await expect(page.getByRole('heading',{name:'New procurement record',exact:true})).toHaveCount(0);
  await create.click();
  const dialog=page.getByRole('dialog',{name:'Recommend award',exact:true});
  await expect(dialog).toBeVisible();
  await expect(dialog.getByRole('button',{name:'Save procurement action',exact:true})).toBeVisible();
  expect(await page.evaluate(()=>document.body.style.overflow)).toBe('hidden');
  await expect(page.locator('.procurement-workspace table')).toHaveCount(1);
  await page.getByRole('tab',{name:'Requirements',exact:true}).evaluate(element=>element.focus());
  expect(await dialog.evaluate(element=>element.contains(document.activeElement))).toBe(true);
  await page.keyboard.press('Escape');
  await expect(dialog).toHaveCount(0);
  await expect(create).toBeFocused();
  expect(await page.evaluate(()=>document.body.style.overflow)).not.toBe('hidden');
  await page.setViewportSize({width:390,height:844});
  await create.click();
  const bounds=await dialog.boundingBox();
  expect(bounds!.width).toBeLessThanOrEqual(390);
  expect(bounds!.height).toBeLessThanOrEqual(844);
  expect(await dialog.evaluate(element=>element.scrollWidth<=element.clientWidth)).toBe(true);
  await page.screenshot({path:'artifacts/record-modal-procurement-mobile.png',fullPage:false});
  await dialog.getByRole('button',{name:'Close dialog',exact:true}).click();
  await expect(create).toBeFocused();
});

test('master record modal cancellation preserves the filtered table', async ({page}) => {
  await login(page);
  await page.goto('/masters/product-categories');
  await page.getByLabel('Search records',{exact:true}).fill('Modal cancellation test filter');
  await page.getByRole('button',{name:'Search',exact:true}).click();
  const create=page.getByRole('button',{name:'+ Add Product category',exact:true});
  await create.click();
  await page.getByRole('dialog').getByLabel('Name',{exact:true}).fill('Unsaved category');
  await page.keyboard.press('Escape');
  await expect(page.getByRole('dialog')).toHaveCount(0);
  await expect(page.getByLabel('Search records',{exact:true})).toHaveValue('Modal cancellation test filter');
  await expect(create).toBeFocused();
});
