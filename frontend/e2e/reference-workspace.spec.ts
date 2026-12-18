import { test, expect, type Page } from '@playwright/test';
import { readFileSync, mkdirSync } from 'node:fs';
import path from 'node:path';

const local = path.resolve(import.meta.dirname, '../../.local');
const credentials: Record<string, string> = JSON.parse(readFileSync(path.join(local, 'demo-accounts.json'), 'utf-8'));
async function signIn(page: Page, username: string) {
  try {
    await page.getByLabel('Username', { exact: true }).fill(username);
    await page.getByLabel('Password', { exact: true }).fill(credentials[username]);
    await page.getByRole('button', { name: 'Sign in', exact: true }).click();
    // The signed-in user shows in the account menu.
    await page.getByRole('button', { name: 'Account menu', exact: true }).click();
    await expect(page.getByRole('region', { name: 'Account' }).getByText(username, { exact: false })).toBeVisible();
    await page.keyboard.press('Escape');
  } catch { throw new Error('Local demo sign-in failed; credentials omitted from diagnostics.'); }
}

test('admin saves and refreshes a party; viewer can inspect but cannot edit', async ({ page }) => {
  const name = `UI Check Broker ${crypto.randomUUID().slice(0, 8)}`;
  let recordId = '';
  let cleanupFailed = false;
  await page.goto('/');
  await signIn(page, 'demo.admin');
  try {
    await expect(page.getByRole('navigation')).toBeVisible();
    await page.getByRole('navigation').getByRole('button', { name: 'All records', exact: true }).click();
    await page.getByRole('navigation').getByRole('button', { name: 'All parties', exact: true }).click();
    await page.getByRole('button', { name: 'New party', exact: true }).click();
    await page.getByLabel('Name', { exact: true }).fill(name);
    await page.getByRole('button', { name: 'Save record', exact: true }).click();
    await expect(page.getByText('Saved to the local database.')).toBeVisible();
    await expect(page).toHaveURL(/id=(?!new)[a-f0-9-]+/);
    recordId = new URLSearchParams(new URL(page.url()).hash.split('?')[1]).get('id')!;
    await page.reload();
    await expect(page.getByLabel('Name', { exact: true })).toHaveValue(name);
    await page.getByLabel('Notes', { exact: true }).fill('Synthetic browser verification record.');
    await page.getByRole('button', { name: 'Save record', exact: true }).click();
    await expect(page.getByText(/Revision 2/)).toBeVisible();
    await page.getByLabel('Search by name').fill(name);
    await page.getByRole('button', { name: 'Search', exact: true }).click();
    await expect(page.getByRole('table').getByText(name, { exact: true })).toBeVisible();
    await page.reload();
    await expect(page.getByLabel('Search by name')).toHaveValue(name);
    await page.getByRole('navigation').getByRole('button', { name: 'Equipment Profiles', exact: true }).click();
    await page.getByRole('button', { name: 'Open DEMO_52FT', exact: true }).click();
    await expect(page.getByLabel('Nominal length (in)', { exact: true })).toHaveValue('624.00');
    await expect(page.getByLabel('Payload capacity (lb)', { exact: true })).toHaveValue('');
    mkdirSync(path.join(local, 'screenshots'), { recursive: true });
    await page.screenshot({ path: path.join(local, 'screenshots/moduload-equipment.png'), fullPage: true });
    await page.getByRole('button', { name: 'Account menu', exact: true }).click();
    await page.getByRole('button', { name: 'Sign out', exact: true }).click();
    await signIn(page, 'demo.viewer');
    await page.getByRole('navigation').getByRole('button', { name: 'All parties', exact: true }).click();
    await expect(page.getByRole('button', { name: 'New party', exact: true })).toHaveCount(0);
    await page.getByRole('button', { name: 'Open Aster Freight Demo', exact: true }).click();
    await expect(page.getByLabel('Name', { exact: true })).toHaveAttribute('readonly', '');
    await expect(page.getByRole('button', { name: 'Save record', exact: true })).toHaveCount(0);
    await page.setViewportSize({ width: 390, height: 844 });
    await page.getByRole('button', { name: 'Open the menu', exact: true }).click();
    await expect(page.getByRole('navigation').getByRole('button', { name: 'All locations', exact: true })).toBeInViewport();
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  } finally {
    if (recordId) {
      // Keep history; only deactivate the synthetic row created by this test.
      try {
        const response = await page.request.post('/api/v1/auth/login', { headers: { Origin: 'http://127.0.0.1:5173' }, data: { username: 'demo.admin', password: credentials['demo.admin'] } });
        const identity = await response.json();
        const record = await (await page.request.get(`/api/v1/references/parties/${recordId}`)).json();
        const saved = await page.request.patch(`/api/v1/references/parties/${recordId}`, { headers: { Origin: 'http://127.0.0.1:5173', 'X-CSRF-Token': identity.csrf_token, 'Idempotency-Key': crypto.randomUUID() }, data: { name: record.name, roles: record.roles, notes: record.notes, active: false, version: record.version } });
        expect(saved.status()).toBe(200);
      } catch { cleanupFailed = true; }
    }
  }
  expect(cleanupFailed, 'Synthetic browser-test record was deactivated').toBe(false);
});
