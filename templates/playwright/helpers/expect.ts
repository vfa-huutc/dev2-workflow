import { test, type Locator, type Page } from '@playwright/test';

/**
 * Wrap the assertions for ONE line of the test case's Expected result.
 * `text` must equal that line exactly: the collector matches steps "EXP: <text>"
 * against the Excel Expected lines, and a line with no matching step can never be OK.
 */
export function expectation<T>(text: string, body: () => Promise<T>): Promise<T> {
  return test.step(`EXP: ${text}`, body);
}

/**
 * Wrap ONE action of the test (seed data, set the clock, open a URL, click, upload…) so the report can list how to
 * reproduce the case by hand. Write it for a tester, with the concrete values used: "Seed SNR_CUSTOMER_MST_BCP:
 * OfficeCode=123, CustomerCode=456789, YCustomerType=1", "Open /roboad/buy/input as 123-456789 (mobile)", "Tap [追加で運用]".
 * Never put secrets in the text (passwords, real tokens); say "a valid id80 for 123-456789" instead.
 */
export function step<T>(text: string, body: () => Promise<T>): Promise<T> {
  return test.step(`STEP: ${text}`, body);
}

/** Mark the current test as not automatable for a stated reason (becomes "Not test"). */
export function notTest(reason: string): void {
  test.info().annotations.push({ type: 'not-test', description: reason });
  test.skip(true, reason);
}

/**
 * Attach a screenshot that shows what an expectation checks, for the expectation-verifier: the element (table rows,
 * message, badge) when given, else the full page. Call inside the expectation, after the assertion.
 */
export async function shot(page: Page, label: string, target?: Locator): Promise<void> {
  const body = target ? await target.screenshot() : await page.screenshot({ fullPage: true });
  await test.info().attach(label, { body, contentType: 'image/png' });
}
