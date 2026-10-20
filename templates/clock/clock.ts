import { writeFileSync } from 'node:fs';

/**
 * Move the app's clock (fake-clock.cjs preloaded into the app). `at` is an ISO instant with offset,
 * e.g. '2026-11-20T06:15:00+09:00'. Waits until the app has picked it up (it re-reads every 100 ms).
 */
export async function setClock(at: string | null) {
  const file = process.env.QA_CLOCK_FILE;
  if (!file) throw new Error('QA_CLOCK_FILE is not set: the app must be started with the fake clock (see qa/profile.md)');
  writeFileSync(file, at ? JSON.stringify({ at, written: Date.now() }) : '');
  await new Promise((r) => setTimeout(r, 300));
}
