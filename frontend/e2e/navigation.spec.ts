import { test, expect } from '@playwright/test';
import { readFileSync } from 'node:fs';
import path from 'node:path';

test('unsaved shipment survives cancelled Back, Forward and reload', async ({ page }) => {
  const credentials = JSON.parse(readFileSync(path.resolve(import.meta.dirname, '../../.local/demo-accounts.json'), 'utf8'));
  await page.goto('/#/shipments');
  try {
    await page.getByLabel('Username', { exact: true }).fill('demo.admin');
    await page.getByLabel('Password', { exact: true }).fill(credentials['demo.admin']);
    await page.getByRole('button', { name: 'Sign in', exact: true }).click();
    await expect(page.getByRole('heading', { name: 'Shipments', exact: true })).toBeVisible();
  } catch { throw new Error('Demo sign-in failed; credentials omitted.'); }
  const nav = page.getByRole('navigation');
  await nav.getByRole('button', { name: 'Company Fleet', exact: true }).click();
  await nav.getByRole('button', { name: 'Shipments', exact: true }).click();
  // Open an empty manual draft without creating any database record.
  await page.evaluate(() => { window.location.hash = '/shipments?id=new'; });
  const notes = page.getByRole('textbox', { name: 'Notes', exact: true }).first();
  await notes.fill('Unsaved browser history verification');
  let prompts = 0;
  page.on('dialog', async dialog => { prompts++; await dialog.dismiss(); });
  await page.evaluate(() => history.back());
  await expect.poll(() => prompts).toBe(1);
  await expect(page).toHaveURL(/id=new/);
  await expect(notes).toHaveValue('Unsaved browser history verification', { timeout: 15000 });
  await nav.getByRole('button', { name: 'Company Fleet', exact: true }).click();
  await expect.poll(() => prompts).toBe(2);
  await expect(notes).toHaveValue('Unsaved browser history verification');
  page.removeAllListeners('dialog');
  page.once('dialog', dialog => dialog.accept());
  await page.evaluate(() => history.back());
  await expect(page).toHaveURL(/#\/shipments$/);
  await page.evaluate(() => history.forward());
  await expect(page).toHaveURL(/id=new/);
  await expect(notes).toHaveValue('');
  // Forward history must survive a cancelled Back traversal.
  await notes.fill('Keep through reload');
  const reloadDialog = new Promise<void>(resolve => page.once('dialog', async dialog => { await dialog.dismiss(); resolve(); }));
  await page.evaluate(() => { setTimeout(() => location.reload(), 0); });
  await reloadDialog;
  await expect(notes).toHaveValue('Keep through reload');
});
