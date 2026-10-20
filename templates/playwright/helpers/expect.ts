import { test } from '@playwright/test';

/**
 * Wrap the assertions for ONE line of the test case's Expected result.
 * `text` must equal that line exactly: the collector matches steps "EXP: <text>"
 * against the Excel Expected lines, and a line with no matching step can never be OK.
 */
export function expectation<T>(text: string, body: () => Promise<T>): Promise<T> {
  return test.step(`EXP: ${text}`, body);
}

/** Mark the current test as not automatable for a stated reason (becomes "Not test"). */
export function notTest(reason: string): void {
  test.info().annotations.push({ type: 'not-test', description: reason });
  test.skip(true, reason);
}
