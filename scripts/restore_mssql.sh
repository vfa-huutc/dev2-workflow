#!/usr/bin/env bash
# Fresh-restore a SQL Server .bak (dev dump) into a local docker container.
#   mssql_restore.sh <container> <bak_path> <db_name>
# Prints BACKUP_FINISH_DATE=<yyyy-mm-dd hh:mm:ss> — the real age of the dump
# (the local file time is only the download time). Needs MSSQL_SA_PASSWORD in env.
set -euo pipefail

CONTAINER=${1:?container}; BAK=${2:?bak_path}; DB=${3:?db_name}
: "${MSSQL_SA_PASSWORD:?set MSSQL_SA_PASSWORD}"
[[ -f "$BAK" ]] || { echo "dump not found: $BAK — download the latest dev dump first" >&2; exit 1; }
[[ "$DB" =~ ^[A-Za-z0-9_]+$ ]] || { echo "invalid db name: $DB" >&2; exit 1; }

NAME=$(basename "$BAK")
IN="/var/opt/mssql/backup/$NAME"
docker exec -u root "$CONTAINER" mkdir -p /var/opt/mssql/backup
docker cp "$BAK" "$CONTAINER:$IN"
docker exec -u root "$CONTAINER" chown -R mssql /var/opt/mssql/backup 2>/dev/null || true

sqlcmd() {
  local bin=/opt/mssql-tools18/bin/sqlcmd
  docker exec "$CONTAINER" test -x "$bin" || bin=/opt/mssql-tools/bin/sqlcmd
  docker exec "$CONTAINER" "$bin" -S localhost -U sa -P "$MSSQL_SA_PASSWORD" -C -b -h -1 -W -Q "SET NOCOUNT ON; $1"
}

# Logical file names come from the dump; MOVE them into the container's data dir.
MOVES=$(sqlcmd "DECLARE @f TABLE (LogicalName nvarchar(128),PhysicalName nvarchar(260),Type char(1),FileGroupName nvarchar(128),Size numeric(20,0),MaxSize numeric(20,0),FileId bigint,CreateLSN numeric(25,0),DropLSN numeric(25,0),UniqueId uniqueidentifier,ReadOnlyLSN numeric(25,0),ReadWriteLSN numeric(25,0),BackupSizeInBytes bigint,SourceBlockSize int,FileGroupId int,LogGroupGUID uniqueidentifier,DifferentialBaseLSN numeric(25,0),DifferentialBaseGUID uniqueidentifier,IsReadOnly bit,IsPresent bit,TDEThumbprint varbinary(32),SnapshotUrl nvarchar(360));
INSERT @f EXEC('RESTORE FILELISTONLY FROM DISK = N''$IN''');
SELECT STRING_AGG(CAST('MOVE N''' + LogicalName + ''' TO N''/var/opt/mssql/data/${DB}_' + LogicalName + CASE Type WHEN 'L' THEN '.ldf' ELSE '.mdf' END + '''' AS nvarchar(max)), ', ') FROM @f;" | head -1)

sqlcmd "IF DB_ID(N'$DB') IS NOT NULL ALTER DATABASE [$DB] SET SINGLE_USER WITH ROLLBACK IMMEDIATE;
RESTORE DATABASE [$DB] FROM DISK = N'$IN' WITH REPLACE, $MOVES;
ALTER DATABASE [$DB] SET MULTI_USER;" >/dev/null

DATE=$(sqlcmd "SELECT TOP 1 CONVERT(varchar(19), bs.backup_finish_date, 120) FROM msdb.dbo.restorehistory rh
JOIN msdb.dbo.backupset bs ON bs.backup_set_id = rh.backup_set_id
WHERE rh.destination_database_name = N'$DB' ORDER BY rh.restore_date DESC;" | head -1)
echo "restored $NAME -> $DB"
echo "BACKUP_FINISH_DATE=$DATE"
