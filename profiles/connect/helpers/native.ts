import type { Page } from '@playwright/test';
import { test } from '@playwright/test';

/**
 * Stub the native bridge. RoboAdvisor talks to the app through `connectSecApp://` links;
 * in a browser those go nowhere, so record them instead. Call before page.goto().
 * ponytail: catches anchor clicks + window.open/location.assign only; extend if the app adds other bridge calls.
 */
export async function stubNative(page: Page, scheme = 'connectSecApp://') {
  await page.addInitScript((scheme) => {
    const calls: string[] = ((window as any).__nativeCalls = []);
    const hit = (u: unknown) => typeof u === 'string' && u.startsWith(scheme) && (calls.push(u), true);
    document.addEventListener('click', (e) => {
      const a = (e.target as Element)?.closest?.('a');
      if (a && hit(a.getAttribute('href'))) e.preventDefault();
    }, true);
    const open = window.open.bind(window);
    window.open = ((u?: string | URL, ...r: any[]) => (hit(String(u)) ? null : open(u as any, ...r))) as any;
    const assign = window.location.assign.bind(window.location);
    window.location.assign = (u: string | URL) => { if (!hit(String(u))) assign(u); };
  }, scheme);
}

/** Native calls made so far; attached as evidence. */
export async function nativeCalls(page: Page): Promise<string[]> {
  const calls: string[] = await page.evaluate(() => (window as any).__nativeCalls ?? []);
  await test.info().attach('native-calls', { body: JSON.stringify(calls, null, 1), contentType: 'application/json' });
  return calls;
}
