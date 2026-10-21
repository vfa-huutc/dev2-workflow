// dev2-workflow migrate step: build every data source's schema from its TypeORM entities (LOCAL DB ONLY).
// Run via qa/migrate.sh. Refuses to touch anything that is not localhost.
// DB_CONFIG_MODULE (relative to REPO_DIR, e.g. src/configs/db/msSql) must export the app's TypeORM option objects;
// every exported object with a `type` and a `database` is synced.
import 'reflect-metadata';
import { DataSource, DataSourceOptions } from 'typeorm';
// The project repo lives outside this workspace: REPO_DIR / DB_CONFIG_MODULE are set by qa/migrate.sh.
// eslint-disable-next-line @typescript-eslint/no-var-requires
const mod = require(`${process.env.REPO_DIR}/${process.env.DB_CONFIG_MODULE}`);
const configs = [...new Set(Object.values(mod))].filter(
  (c: any) => c && typeof c === 'object' && 'type' in c && 'database' in c,
) as unknown as (DataSourceOptions & { host?: string; database: string; name?: string })[];

const local = { encrypt: true, trustServerCertificate: true };

async function main() {
  for (const c of configs) {
    if (!['localhost', '127.0.0.1'].includes(String(c.host))) throw new Error(`refusing non-local host for ${c.name ?? 'default'}: ${c.host}`);
  }
  const master = new DataSource({ ...(configs[0] as any), name: 'qa-master', database: 'master', entities: [], options: local });
  await master.initialize();
  // Fresh every run: drop and recreate this project's own databases (the server is shared, so no `down -v`).
  for (const db of new Set(configs.map((c) => String(c.database)))) {
    if (!/^\w+$/.test(db) || ['master', 'model', 'msdb', 'tempdb'].includes(db.toLowerCase())) throw new Error(`refusing database name: ${db}`);
    await master.query(`IF DB_ID(N'${db}') IS NOT NULL BEGIN ALTER DATABASE [${db}] SET SINGLE_USER WITH ROLLBACK IMMEDIATE; DROP DATABASE [${db}] END`);
    await master.query(`CREATE DATABASE [${db}]`);
  }
  await master.destroy();

  let failed = 0;
  for (const c of configs) {
    const label = `${c.name ?? 'default'} -> ${c.database}`;
    const opts = { ...(c as any), logging: process.env.QA_SYNC_LOG ? ['error'] : false, options: { ...(c as any).options, ...local } };
    // Several entity classes map the same table (e.g. one table used by an app module and a batch module)
    // with different columns; syncing all of them flips columns back and forth. Keep the widest entity per table.
    const probe = new DataSource({ ...opts, synchronize: false });
    await probe.initialize();
    const widest = new Map<string, { target: any; cols: number }>();
    for (const m of probe.entityMetadatas) {
      const cur = widest.get(m.tableName);
      if (!cur || m.columns.length > cur.cols) widest.set(m.tableName, { target: m.target, cols: m.columns.length });
    }
    const dupes = probe.entityMetadatas.length - widest.size;
    // Columns that exist only on the narrower duplicate entities are added afterwards (nullable), so the table is the
    // UNION of all mappings — a column only one module's entity declares must still exist.
    const extra: { table: string; name: string; type: string }[] = [];
    for (const m of probe.entityMetadatas) {
      const base = probe.entityMetadatas.find((x) => x.target === widest.get(m.tableName)!.target)!;
      if (base === m) continue;
      for (const col of m.columns) {
        if (base.columns.some((b) => b.databaseName === col.databaseName)) continue;
        if (extra.some((e) => e.table === m.tableName && e.name === col.databaseName)) continue;
        let type = String(probe.driver.normalizeType(col));
        if (col.length) type += `(${col.length})`;
        else if (col.precision) type += `(${col.precision},${col.scale ?? 0})`;
        else if (/char/.test(type)) type += '(255)';
        extra.push({ table: m.tableName, name: col.databaseName, type });
      }
    }
    await probe.destroy();
    const ds = new DataSource({ ...opts, entities: [...widest.values()].map((w) => w.target), synchronize: false });
    try {
      await ds.initialize();
      // ponytail: FKs dropped — some entity FKs reference non-unique columns and SQL Server rejects
      // them; the local test DB only needs tables/columns/indexes. Add FKs back per entity if a case asserts cascade behaviour.
      for (const m of ds.entityMetadatas) m.foreignKeys = [];
      await ds.synchronize();
      for (const e of extra) await ds.query(`ALTER TABLE [${e.table}] ADD [${e.name}] ${e.type} NULL`);
      console.log(`OK   ${label} (${ds.entityMetadatas.length} tables${dupes ? `, ${dupes} duplicate mappings merged, +${extra.length} columns` : ''})`);
    } catch (e) {
      failed++;
      console.error(`FAIL ${label}: ${(e as Error).message}`);
    } finally {
      if (ds.isInitialized) await ds.destroy();
    }
  }
  process.exit(failed ? 1 : 0);
}

main().catch((e) => {
  console.error(e);
  process.exit(1);
});
