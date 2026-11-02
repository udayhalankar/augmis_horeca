import {expect,type Page,type Locator} from '@playwright/test';
export async function chooseReference(scope:Page|Locator,label:string,search:string,id?:string){
 const input=scope.getByRole('combobox',{name:label,exact:true});
 // Clear an existing single selection before replacing it. Its asynchronously
 // resolved label must not race Playwright's text selection/fill operation.
 const clear=scope.getByRole('button',{name:`Clear ${label}`,exact:true});
 if(await clear.count()&&await input.inputValue()){await clear.click();await expect(input).toHaveValue('');}
 await input.fill(id?search:search.split(' — ')[0]);
 const option=id?scope.locator(`[role="option"][data-record-id="${id}"]`):scope.getByRole('option').filter({hasText:search}).first();
 await expect(option).toBeVisible();await option.click();
}
