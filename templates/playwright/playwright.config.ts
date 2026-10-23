import { defineConfig, devices } from '@playwright/test';
import { existsSync, readFileSync } from 'node:fs';
import { homedir } from 'node:os';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import dotenv from 'dotenv';

// This folder is committed in the project repo (config.tests.dir, default tests/e2e-playwright/). Secrets and runs are not:
// env comes from the dev2 workspace (~/.dev2-workflow/projects.json maps this repo -> workspace), else ./.env.
const here = dirname(fileURLToPath(import.meta.url));
// Repo root = nearest parent with .git (this folder sits at <repo>/<tests.dir>, default tests/e2e-playwright).
let repo = here;
while (!existsSync(join(repo, '.git')) && dirname(repo) !== repo) repo = dirname(repo);
const map = join(homedir(), '.dev2-workflow', 'projects.json');
const ws = existsSync(map) ? (JSON.parse(readFileSync(map, 'utf8')) as Record<string, string>)[repo] : undefined;
dotenv.config({ path: process.env.DEV2_ENV_FILE ?? (ws && existsSync(join(ws, 'qa', 'e2e.env')) ? join(ws, 'qa', 'e2e.env') : join(here, '.env')) });

// Browser settings are committed next to this file (written by /dev2-workflow:setup).
type Browser = { device?: 'mobile' | 'desktop'; viewport?: [number, number]; user_agent?: string; locale?: string; timezone?: string };
const b: Browser = JSON.parse(readFileSync(join(here, 'e2e.config.json'), 'utf8')).browser ?? {};
const mobile = b.device === 'mobile';
const [width, height] = b.viewport ?? (mobile ? [375, 812] : [1440, 900]);

// RUN_DIR / SPEC_DIR are set by /dev2-workflow:test-run (RUN_DIR lives in the workspace, never in the repo).
const runDir = process.env.RUN_DIR ?? join(ws ?? here, 'run-local');
// PW_PASS=-pass2 for a re-run pass of some tests: its own report + outputs, so the first pass's evidence is kept
// (run_results.py collect merges pw-report.json + pw-report-pass<n>.json in pass order; other names are refused).
const pass = process.env.PW_PASS ?? '';
// PW_MEDIA=failures (a test-run speed option the dev picks): video + trace only for failing tests. Screenshots,
// shot() and DB snapshots, which the verifier reads, are always kept.
const media: 'on' | 'retain-on-failure' = process.env.PW_MEDIA === 'failures' ? 'retain-on-failure' : 'on';

export default defineConfig({
  testDir: process.env.SPEC_DIR ?? 'specs',
  testMatch: '**/*.pw.ts', // not *.spec.ts: the repo's own jest/vitest would pick those up
  outputDir: `${runDir}/pw${pass}`,
  // Flaky guard: a failed test is re-run once; NG then OK is reported as "flaky".
  retries: 1,
  workers: 1, // one shared local DB
  reporter: [['json', { outputFile: `${runDir}/pw-report${pass}.json` }], ['list']],
  use: {
    ...devices['Desktop Chrome'],
    baseURL: process.env.APP_URL,
    viewport: { width, height },
    ...(b.user_agent ? { userAgent: b.user_agent } : {}),
    isMobile: mobile,
    hasTouch: mobile,
    locale: b.locale,
    timezoneId: b.timezone,
    video: media,
    trace: media,
    screenshot: { mode: 'on', fullPage: true }, // long lists / wide tables must be visible to the verifier
  },
});
