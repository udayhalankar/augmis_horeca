/* Read-only browser acceptance on this project's existing demo company. */
const fs = require('node:fs');
const path = require('node:path');
const {chromium} = require('playwright');
const root = path.resolve(__dirname, '..');
(async () => {
  const owner = JSON.parse(fs.readFileSync(path.join(root, 'var/demo-india-v1/private-logins.json'), 'utf8')).find(row => row.email.startsWith('ananya.rao@'));
  const browser = await chromium.launch({channel: 'msedge', headless: true});
  const context = await browser.newContext({baseURL: 'http://127.0.0.1:4000'});
  const errors = [], consoleErrors = [];
  try {
    const page = await context.newPage();
    page.on('pageerror', error => errors.push(error.message));
    page.on('console', message => {if (message.type() === 'error') consoleErrors.push({message:message.text(),url:page.url(),location:message.location()});});
    const login = await context.request.post('/api/auth/login', {headers: {Origin: 'http://127.0.0.1:4000'}, data: {email: owner.email, password: owner.password}});
    if (!login.ok()) throw Error('Project demo login failed.');
    await page.goto('/operations');
    await page.getByRole('heading', {name: 'Operations & progress', exact: true}).waitFor();
    await page.getByRole('tab', {name: 'Storage layout', exact: true}).click();
    await page.getByRole('heading', {name: 'Storage locations', exact: true}).waitFor();
    await page.screenshot({path: path.join(root, 'artifacts/es06-10-main-storage.png')});
    await page.goto('/crm');
    await page.getByRole('tab', {name: 'My field day', exact: true}).click();
    await page.getByRole('heading', {name: 'GPS unavailable / declined', exact: true}).waitFor();
    await page.screenshot({path: path.join(root, 'artifacts/es06-10-main-field-day.png')});
    fs.writeFileSync(path.join(root, 'artifacts/es06-10-live-browser.json'), JSON.stringify({pageErrors: errors, consoleErrors, verified: ['demo login', 'operations storage layout', 'CRM field day exception controls'], businessRecordsChanged: false}, null, 2));
    if (errors.length || consoleErrors.length) throw Error('Browser errors detected; review the project acceptance artifact.');
    console.log('Live demo operations/storage and field-day controls passed without browser errors on port 4000.');
  } finally {
    await context.request.post('/api/auth/logout', {headers: {Origin: 'http://127.0.0.1:4000'}}).catch(() => {});
    await context.close(); await browser.close();
  }
})().catch(error => {console.error(String(error.message).split('\n')[0]); process.exit(1);});
