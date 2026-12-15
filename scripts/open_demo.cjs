// Open only the project-owned browser profile; never use the user's personal profile.
const { chromium } = require('../frontend/node_modules/@playwright/test');
const fs = require('node:fs');
const path = require('node:path');
const root = path.resolve(__dirname, '..');

(async () => {
  const context = await chromium.launchPersistentContext(path.join(root, '.local/browser-profile'), {
    channel: 'msedge', headless: false, viewport: null,
  });
  const page = context.pages()[0] || await context.newPage();
  await page.goto('http://127.0.0.1:5173/#/overview');
  await page.waitForFunction(() => document.querySelector('input[type="password"]') || document.querySelector('.account-label'));
  if (await page.locator('input[type="password"]').isVisible()) {
    const credentials = JSON.parse(fs.readFileSync(path.join(root, '.local/demo-accounts.json'), 'utf-8'));
    await page.getByLabel('Username', { exact: true }).fill('demo.admin');
    await page.getByLabel('Password', { exact: true }).fill(credentials['demo.admin']);
    await page.getByRole('button', { name: 'Sign in', exact: true }).click();
    await page.getByRole('heading', { name: 'Welcome to Cubature' }).waitFor();
  }
  console.log('Cubature is open in the local demo browser. No credentials printed.');
  context.on('close', () => process.exit(0));
})().catch(() => { console.error('Could not open the local demo browser. Credentials were not logged.'); process.exit(1); });
