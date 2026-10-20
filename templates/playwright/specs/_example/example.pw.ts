// Example generated spec (specs/<feature>/*.pw.ts — NOT .spec.ts, which repo unit-test runners like jest pick up) — copy the pattern, then delete this folder.
// One test per TC id; the title starts with the id; every Expected line is one expectation().
import { test, expect } from '@playwright/test';
import { expectation } from '../../helpers/expect';

test('TC-example-0001 home page loads', async ({ page }) => {
  await page.goto('/');
  await expectation('Page is displayed', async () => {
    await expect(page.locator('body')).toBeVisible();
  });
});
