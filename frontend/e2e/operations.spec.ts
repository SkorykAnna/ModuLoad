import { test, expect, type APIRequestContext, type Page } from '@playwright/test';
import { createHash } from 'node:crypto';
import { mkdirSync, readFileSync } from 'node:fs';
import path from 'node:path';
import { openPage } from './menu';

/*
 * Golden path of plan R6 on the synthetic scenario pack (resource-demo-v1 must be applied):
 * local pickup → warehouse receipt → trip load plan → loading → dispatch → delivery → POD.
 * API calls prepare what the screen under test does not own; each screen step is a real click.
 */
const local = path.resolve(import.meta.dirname, '../../.local');
const shots = path.join(local, 'screenshots');
const credentials: Record<string, string> = JSON.parse(readFileSync(path.join(local, 'demo-accounts.json'), 'utf-8'));

/** The seed's deterministic IDs: uuid5(NAMESPACE_URL, "moduload:resource-demo-v1:<code>"). */
export function sid(code: string): string {
  const namespace = Buffer.from('6ba7b8119dad11d180b400c04fd430c8', 'hex');
  const hash = createHash('sha1').update(namespace).update(`moduload:resource-demo-v1:${code}`).digest();
  hash[6] = (hash[6] & 0x0f) | 0x50;
  hash[8] = (hash[8] & 0x3f) | 0x80;
  const hex = hash.subarray(0, 16).toString('hex');
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
}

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

function api(request: APIRequestContext, csrf: string) {
  const headers = () => ({ Origin: 'http://127.0.0.1:5173', 'X-CSRF-Token': csrf, 'Idempotency-Key': crypto.randomUUID() });
  return {
    get: async (url: string) => (await request.get(`/api/v1${url}`)).json(),
    send: async (method: 'post' | 'put' | 'patch', url: string, data: unknown) => {
      const response = await request[method](`/api/v1${url}`, { headers: headers(), data });
      expect(response.ok(), `${method.toUpperCase()} ${url}: ${response.status()}`).toBeTruthy();
      return response.json();
    },
  };
}

test('local pickup, receiving, load plan, loading, delivery and POD', async ({ page }) => {
  mkdirSync(shots, { recursive: true });
  await page.goto('/');
  await signIn(page, 'demo.admin');
  const session = await page.request.get('/api/v1/auth/session');
  const call = api(page.request, (await session.json()).csrf_token);
  const now = () => new Date().toISOString();

  // Local pickup of S09 (6 pallets at Orchard Packing) bound for the Demo Hub.
  const shipment = await call.get(`/shipments/${sid('S09')}`);
  const cargo = shipment.cargo_lines[0];
  const start = new Date(Date.now() - 3 * 3600000);
  // A pickup at the shipper needs its BOL and cargo photo on file first (ADR 0020 / 0025).
  const stop = shipment.stops.find((item: { id: string }) => item.id === cargo.pickup_stop_id);
  for (const [kind, bytes] of [['BOL', Buffer.from('%PDF-1.4\n% e2e BOL\n')], ['CARGO_PHOTO', Buffer.concat([Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]), Buffer.alloc(24)])]] as const) {
    const uploaded = await page.request.post(`/api/v1/shipments/${shipment.id}/documents?kind=${kind}&stop_id=${stop.id}`, {
      headers: { Origin: 'http://127.0.0.1:5173', 'X-CSRF-Token': (await (await page.request.get('/api/v1/auth/session')).json()).csrf_token, 'Idempotency-Key': crypto.randomUUID(), 'Content-Type': 'application/octet-stream' },
      data: bytes,
    });
    expect(uploaded.ok(), `upload ${kind}: ${uploaded.status()}`).toBeTruthy();
  }
  const task = await call.send('post', '/local-tasks', {
    title: 'E2E S09 pickup', task_type: 'PICKUP', planned_start: start.toISOString(), planned_end: new Date(start.getTime() + 3600000).toISOString(),
    driver_id: sid('D03'), vehicle_id: sid('V03'),
    legs: [{ shipment_id: shipment.id, cargo_line_id: cargo.id, origin_id: sid('F03'), destination_id: sid('W01'), expected_quantity: cargo.quantity }],
  });
  await call.send('post', `/local-tasks/${task.id}/actions`, { action: 'DISPATCH', version: task.version });
  await call.send('post', `/local-tasks/${task.id}/events`, { version: task.version + 1, kind: 'PICKUP', occurred_at: now(), leg_id: task.legs[0].id, quantity: cargo.quantity });

  // Warehouse screen: receive 6 with the keyboard only.
  await openPage(page, 'Warehouse');
  await page.getByLabel('Warehouse or cross-dock').selectOption(sid('W01'));
  await page.getByRole('button', { name: `Receive ${shipment.internal_ref}` }).first().click();
  const form = page.getByRole('form', { name: 'Receive freight' });
  await form.getByLabel('Bin').focus();
  await page.keyboard.type('1-A');
  await form.getByRole('button', { name: 'Confirm receipt' }).focus();
  await page.keyboard.press('Enter');
  const unitPanel = page.getByRole('region', { name: /Handling unit HU-/ });
  await expect(unitPanel).toContainText('available 6.00');
  await page.screenshot({ path: path.join(shots, 'r6-warehouse.png'), fullPage: true });
  const unitId = new URL(page.url()).hash.match(/unit=([0-9a-f-]+)/)?.[1] ?? '';
  expect(unitId).not.toBe('');

  // Trip load plan: saved through the API, published and loaded on screen.
  const trip = await call.send('post', '/trips', { driver_id: sid('D08'), vehicle_id: sid('V08') });
  await call.send('put', `/trips/${trip.id}/plan`, {
    version: trip.version, stops: [{ location_id: sid('W01') }, { location_id: sid('F11') }],
    allocations: [{ shipment_id: shipment.id, cargo_line_id: cargo.id, unit_id: unitId, pickup_stop: 0, delivery_stop: 1, quantity: '6' }],
  });
  await page.goto(`/#/trips?id=${trip.id}`);
  const plan = page.getByRole('region', { name: 'Load plan' });
  await expect(plan).toContainText('Fits');
  await plan.getByRole('button', { name: 'Publish plan' }).click();
  await expect(plan).toContainText('Published revision 1');
  const execution = page.getByRole('region', { name: 'Loading and delivery' });
  await execution.getByLabel(/^Freight/).selectOption({ index: 1 });
  await execution.getByLabel(/^Event/).selectOption('LOAD');
  await execution.getByRole('button', { name: /Confirm loaded from stock/ }).click();
  await expect(execution).toContainText('On board now: 6.00');
  await page.screenshot({ path: path.join(shots, 'r6-trip-plan.png'), fullPage: true });

  // Dispatch freezes the manifest; delivery and POD are confirmed separately.
  const current = await call.get(`/trips/${trip.id}`);
  await call.send('patch', `/trips/${trip.id}`, { version: current.version, status: 'DISPATCHED' });
  await page.reload();
  await expect(execution).toContainText('Manifest frozen at dispatch');
  await execution.getByLabel(/^Freight/).selectOption({ index: 1 });
  await execution.getByLabel(/^Event/).selectOption('DELIVER');
  await execution.getByRole('button', { name: /Confirm delivered/ }).click();
  await expect(execution).toContainText('On board now: 0.00');
  await execution.getByLabel(/^Shipment/).selectOption(shipment.id);
  await execution.getByLabel('POD file').setInputFiles({ name: 'POD-E2E-1.pdf', mimeType: 'application/pdf', buffer: Buffer.from('%PDF-1.4\n% e2e POD\n') });
  await execution.getByRole('button', { name: 'Upload POD' }).click();
  await expect(execution).toContainText('POD-E2E-1.pdf');

  // The shipment shows its paperwork: the POD is on file for the delivery stop.
  await page.goto(`/#/shipments?id=${shipment.id}`);
  const documents = page.getByRole('region', { name: 'Documents' });
  await expect(documents).toContainText('POD-E2E-1.pdf');
  await expect(documents.getByRole('list', { name: 'Paperwork by stop' })).toContainText('✓ POD');
  await page.screenshot({ path: path.join(shots, 'r6-delivery.png'), fullPage: true });

  // The phone layout keeps the warehouse screen usable.
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(`/#/warehouse?facility=${sid('W01')}&tab=stock`);
  await expect(page.getByRole('heading', { name: 'On hand' })).toBeVisible();
  await page.screenshot({ path: path.join(shots, 'r6-warehouse-390.png'), fullPage: true });
});
