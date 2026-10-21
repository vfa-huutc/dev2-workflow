import mysql from 'mysql2/promise';
import { test } from '@playwright/test';

let pool: mysql.Pool | undefined;

function getPool(): mysql.Pool {
  if (!process.env.DB_PASSWORD) throw new Error('DB_PASSWORD is not set in the e2e env (workspace qa/e2e.env or tests/e2e-playwright/.env)');
  return (pool ??= mysql.createPool({
    host: process.env.DB_HOST ?? 'localhost',
    port: Number(process.env.DB_PORT ?? 3306),
    user: process.env.DB_USER ?? 'root',
    password: process.env.DB_PASSWORD,
    database: process.env.DB_NAME,
    dateStrings: true,
  }));
}

/** Same API as the other DB helpers: query('SELECT * FROM t WHERE id = @id', { id: 1 }). */
export async function query<T = Record<string, unknown>>(text: string, params: Record<string, unknown> = {}): Promise<T[]> {
  // @name -> driver placeholder; string literals ('a@b.c') and unknown @words are left as they are
  const values: unknown[] = [];
  const sql = text.replace(/'(?:[^']|'')*'|@(\w+)/g, (m, k?: string) =>
    k === undefined || !(k in params) ? m : (values.push(params[k]), '?'));
  const [rows] = await getPool().query(sql, values);
  return (Array.isArray(rows) ? rows : []) as T[];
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
  await pool?.end();
  pool = undefined;
}
