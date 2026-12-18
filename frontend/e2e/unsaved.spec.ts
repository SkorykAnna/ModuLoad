import { test, expect, type Page } from '@playwright/test';
import { readFileSync } from 'node:fs';
import path from 'node:path';
import { sid } from './operations.spec';

/* Unsaved-changes guard (ADR 0025) on the synthetic scenario pack. */
const local = path.resolve(import.meta.dirname, '../../.local');
const credentials: Record<string, string> = JSON.parse(readFileSync(path.join(local, 'demo-accounts.json'), 'utf-8'));

async function signIn(page: Page) {
  await page.goto('/');
  await page.getByLabel('Username', { exact: true }).fill('demo.admin');
  await page.getByLabel('Password', { exact: true }).fill(credentials['demo.admin']);
  await page.getByRole('button', { name: 'Sign in', exact: true }).click();
  await expect(page.getByRole('button', { name: 'Account menu', exact: true })).toBeVisible();
}

test('a directory edit survives a declined switch to another tab', async ({ page }) => {
  await signIn(page);
  await page.goto(`/#/fleet?tab=trucks&id=${sid('V08')}`);
  const detail = page.getByRole('region', { name: 'Record details' });
  await detail.getByRole('tab', { name: 'Equipment', exact: true }).click();
  const editor = page.getByRole('region', { name: 'Equipment on board' });
  await editor.getByRole('button', { name: 'Unknown', exact: true }).first().click();
  await expect(editor.getByText('Unsaved changes')).toBeVisible();
  let asked = '';
  page.once('dialog', async dialog => { asked = dialog.message(); await dialog.dismiss(); });
  await detail.getByRole('tab', { name: 'Status & crew', exact: true }).click();
  await expect.poll(() => asked).toContain('equipment on board');
  await expect(detail.getByRole('tab', { name: 'Equipment', exact: true })).toHaveAttribute('aria-selected', 'true');
  await expect(editor.getByText('Unsaved changes')).toBeVisible();
  // The menu asks the same question; declining keeps the page and the browser history.
  page.once('dialog', dialog => dialog.dismiss());
  await page.getByRole('button', { name: 'Menu', exact: true }).click();
  await page.getByRole('navigation', { name: 'Main navigation' }).getByRole('button', { name: 'Shipments', exact: true }).click();
  await expect(page).toHaveURL(/#\/fleet/);
  await expect(editor.getByText('Unsaved changes')).toBeVisible();
  page.once('dialog', dialog => dialog.accept());
  await detail.getByRole('tab', { name: 'Status & crew', exact: true }).click();
  await expect(detail.getByRole('tab', { name: 'Status & crew', exact: true })).toHaveAttribute('aria-selected', 'true');
});

test('an unsaved load plan is not lost to a reload', async ({ page }) => {
  await signIn(page);
  const csrf = (await (await page.request.get('/api/v1/auth/session')).json()).csrf_token;
  const headers = () => ({ Origin: 'http://127.0.0.1:5173', 'X-CSRF-Token': csrf, 'Idempotency-Key': crypto.randomUUID() });
  const created = await page.request.post('/api/v1/trips', { headers: headers(), data: { driver_id: sid('D09'), vehicle_id: sid('V09') } });
  expect(created.ok()).toBeTruthy();
  const trip = await created.json();
  const saved = await page.request.put(`/api/v1/trips/${trip.id}/plan`, { headers: headers(), data: {
    version: trip.version, stops: [{ location_id: sid('F12') }, { location_id: sid('F07') }], allocations: [] } });
  expect(saved.ok()).toBeTruthy();
  await page.goto(`/#/trips?id=${trip.id}`);
  const plan = page.getByRole('region', { name: 'Load plan' });
  await plan.getByRole('button', { name: 'Move stop 2 up' }).click();
  await expect(plan.getByText(/Unsaved changes/)).toBeVisible();
  const asked = new Promise<string>(resolve => page.once('dialog', async dialog => { const kind = dialog.type(); await dialog.dismiss(); resolve(kind); }));
  await page.evaluate(() => { setTimeout(() => location.reload(), 0); });
  expect(await asked).toBe('beforeunload');
  await expect(plan.getByText(/Unsaved changes/)).toBeVisible();
});
