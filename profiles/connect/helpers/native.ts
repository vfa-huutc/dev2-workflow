import type { Page } from '@playwright/test';
import { test } from '@playwright/test';

const calls = new WeakMap<Page, string[]>();

/**
 * Record native-bridge calls. RoboAdvisor talks to the app through `connectSecApp://` URLs (anchor clicks,
 * location.href / replace, window.open); Chromium drops unknown schemes, so the page stays put and we log them.
 * Page JS cannot see a custom-scheme navigation (no `navigate` event), so this listens on CDP (Chromium only).
 * Call before page.goto().
 */
export async function stubNative(page: Page, scheme = 'connectSecApp://') {
  const list: string[] = [];
  calls.set(page, list);
  const prefix = scheme.toLowerCase();  // Chromium reports the scheme lower-cased
  const cdp = await page.context().newCDPSession(page);
  await cdp.send('Page.enable');
  cdp.on('Page.frameRequestedNavigation', (e: { url: string }) => {
    if (e.url.toLowerCase().startsWith(prefix)) list.push(e.url);
  });
  await page.addInitScript((scheme) => {
    const open = window.open.bind(window);
    window.open = ((u?: string | URL, ...r: any[]) =>
      String(u).toLowerCase().startsWith(scheme) ? (location.href = String(u), null) : open(u as any, ...r)) as any;
  }, prefix);
}

/** Native calls made so far; attached as evidence. */
export async function nativeCalls(page: Page): Promise<string[]> {
  const list = calls.get(page) ?? [];
  await test.info().attach('native-calls', { body: JSON.stringify(list, null, 1), contentType: 'application/json' });
  return list;
}
