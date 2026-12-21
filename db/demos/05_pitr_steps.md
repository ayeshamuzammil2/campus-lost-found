# Backup, WAL and point-in-time recovery (Week 8)

Logical backup (what `backup.sh` does): `pg_dump -Fc` writes a compressed copy of the schema and data.
Restore with `pg_restore` into a new database and verify with `SELECT count(*) FROM items;`.

Physical backup + WAL archiving enables **point-in-time recovery (PITR)**:

1. Enable WAL archiving: `archive_mode = on`, `archive_command = 'cp %p /archive/%f'`, `wal_level = replica`.
2. Take a base backup: `pg_basebackup -D /backup/base -Ft -z -P`.
3. Work normally. Every change is written to the WAL first (write-ahead logging), then archived.
4. Disaster at 14:05 (for example an accidental `DELETE FROM items;` at 14:03).
5. Restore the base backup, set `restore_command = 'cp /archive/%f %p'` and
   `recovery_target_time = '2026-12-20 14:02:59'`, create `recovery.signal`, start PostgreSQL.
6. PostgreSQL replays WAL up to 14:02:59 and stops: the database is back just before the mistake.

RPO (how much data we may lose) is decided by WAL archive frequency; RTO (how long recovery takes) by backup size and replay speed.
