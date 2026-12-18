import type { Page } from '@playwright/test';

/** Open the menu under the ModuLoad logo and go to a page. */
export async function openPage(page: Page, name: string) {
  await page.getByRole('button', { name: 'Menu', exact: true }).click();
  await page.getByRole('navigation', { name: 'Main navigation' }).getByRole('button', { name, exact: true }).click();
}
