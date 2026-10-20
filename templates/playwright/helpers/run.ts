import { execFile } from 'node:child_process';
import { readFile } from 'node:fs/promises';
import { basename } from 'node:path';
import { test } from '@playwright/test';

/**
 * Run a batch / CLI command (from config.batch.run) and attach stdout+stderr as evidence.
 * Never throws on a non-zero exit: the exit code is part of what the test asserts.
 */
export async function runCommand(command: string, opts: { cwd?: string; env?: Record<string, string>; timeoutMs?: number } = {}) {
  const res = await new Promise<{ code: number; stdout: string; stderr: string }>((resolve) => {
    execFile('bash', ['-lc', command], { cwd: opts.cwd, env: { ...process.env, ...opts.env }, timeout: opts.timeoutMs ?? 600_000, maxBuffer: 64 * 1024 * 1024 },
      (err, stdout, stderr) => resolve({ code: err ? (typeof err.code === 'number' ? err.code : 1) : 0, stdout, stderr }));
  });
  await test.info().attach('command-log', {
    body: `$ ${command}\n# exit ${res.code}\n\n--- stdout ---\n${res.stdout}\n--- stderr ---\n${res.stderr}`,
    contentType: 'text/plain',
  });
  return res;
}

/** Attach a file (batch input/output, log) as evidence and return its text. */
export async function attachFile(path: string, label = basename(path)): Promise<string> {
  const body = await readFile(path);
  await test.info().attach(label, { body, contentType: 'text/plain' });
  return body.toString('utf8');
}
