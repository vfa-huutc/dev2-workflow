import sql from 'mssql';
import { test } from '@playwright/test';

let pool: sql.ConnectionPool | undefined;

async function getPool(): Promise<sql.ConnectionPool> {
  if (pool?.connected) return pool;
  if (!process.env.DB_PASSWORD) throw new Error('DB_PASSWORD is not set in the e2e env (workspace qa/e2e.env or tests/e2e-playwright/.env)');
  pool = await sql.connect({
    server: process.env.DB_HOST ?? 'localhost',
    port: Number(process.env.DB_PORT ?? 1433),
    user: process.env.DB_USER ?? 'sa',
    password: process.env.DB_PASSWORD,
    database: process.env.DB_NAME,
    // Match the app's driver setting: TypeORM's mssql default is useUTC false (naive local datetimes, TZ of the process).
    // If the app sets useUTC true, change this too — otherwise every seeded datetime is shifted by the UTC offset.
    options: { encrypt: true, trustServerCertificate: true, useUTC: false },
  });
  return pool;
}

/** Run a parameterised query: query('SELECT * FROM t WHERE id = @id', { id: 1 }). */
export async function query<T = Record<string, unknown>>(text: string, params: Record<string, unknown> = {}): Promise<T[]> {
  const req = (await getPool()).request();
  // Dates go as datetime2 (100 ns): the driver's default `datetime` rounds to 3.33 ms (…59.999 → next second).
  for (const [k, v] of Object.entries(params)) (v instanceof Date ? req.input(k, sql.DateTime2(7), v) : req.input(k, v));
  return (await req.query<T>(text)).recordset ?? [];
}

/** Query and attach the rows as evidence (e.g. label "db-before" / "db-after"). */
// 'YYYY-MM-DD hh:mm:ss.mmm' in the run's TZ (= the app's). Every field is named: with only fractionalSecondDigits,
// toLocaleString prints the milliseconds alone.
const localTime = (v: string) =>
  new Date(v).toLocaleString('sv-SE', { timeZone: process.env.TZ, year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit',
    minute: '2-digit', second: '2-digit', hourCycle: 'h23', fractionalSecondDigits: 3 } as Intl.DateTimeFormatOptions).replace(',', '.');

export async function snapshot(label: string, text: string, params: Record<string, unknown> = {}) {
  const rows = await query(text, params);
  // Dates as local wall-clock time (TZ of the run, = the app's), not UTC ISO, so evidence reads like the DB.
  // Keeps ms; a JS Date cannot hold µs — select such columns as text in the SQL when a boundary case needs them.
  const local = (_k: string, v: unknown) =>
    typeof v === 'string' && /^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d+)?Z$/.test(v) ? localTime(v) : v;
  await test.info().attach(label, { body: JSON.stringify({ sql: text, params, rows }, local, 1), contentType: 'application/json' });
  return rows;
}

export async function closeDb() {
  await pool?.close();
  pool = undefined;
}
