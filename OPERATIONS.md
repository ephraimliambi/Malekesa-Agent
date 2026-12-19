# Malekesa WhatsApp production checklist

Record the operator, date, release revision and evidence for each check. Leave unverified items unchecked. Financial approvals remain dry runs.

## Before accepting traffic

- [ ] Run `uv sync --locked` and `.venv\Scripts\pytest.exe -q` on the release revision. Repeat the offline drill below.
- [ ] Run under a dedicated service account. Restrict access to the environment, data, private downloads and backups. Keep secrets out of Git, support tickets, command lines and diagnostic captures.
- [ ] Provision META_APP_SECRET, WHATSAPP_VERIFY_TOKEN, WHATSAPP_ACCESS_TOKEN, WHATSAPP_PHONE_NUMBER_ID and AUTHORIZED_WHATSAPP_PHONES. Set WHATSAPP_OWNER_PHONE explicitly to an authorized international number. Otherwise BOSS_PHONE_1 is used. Verify the account and owner independently before enabling delivery.
- [ ] Check the host clock and local date. Verify data/malekesa.db exists, passes integrity checks and contains exactly one seven-day period covering today. Compare a known weekly report with the ledger. Never seed production with drill data.
- [ ] Put a production WSGI server serving `app.whatsapp.webhook:app` behind HTTPS. Disable debug, reload and interactive tracebacks. Restrict direct backend access. Configure request limits, timeouts and rate limits at the proxy.
- [ ] Disable request query strings, headers, bodies, signed URLs and exception payloads in proxy, WSGI, tracing and monitoring logs. Check with synthetic markers before using live credentials. The application cannot sanitize upstream logs.
- [ ] Configure Meta's callback at `/webhook`. Check verification, rejection of bad signatures and successful signed event processing. Use a controlled test account for authorized delivery tests.
- [ ] Supervise the webhook and `.venv\Scripts\python.exe -m app.whatsapp.media_worker` separately with restart on failure, the same workspace, environment and persistent local storage. Restrict parser memory and CPU. Check free disk space and write permissions.
- [ ] Verify `GET /health` returns 200. This only checks the web process. Exercise a test PDF, NO, dry-run YES, replay and Report this week. Verify non-owner access is denied and the ledger is unchanged.
- [ ] Agree backup frequency, retention, maximum data loss and recovery time with the owner. Encrypt backups and keep a separate restricted copy. Record the latest successful restore time.

## Monitor and respond

Check webhook 5xx rates, worker uptime, disk space, backup age and queue counts. Inspect only aggregates on the WhatsApp database.

```sql
SELECT stage, COUNT(*) AS jobs, MAX(attempts) AS attempts,
       MIN(CASE WHEN stage IN ('download','parse','notify','reject')
                THEN due END) AS earliest_due_unix
FROM media_jobs GROUP BY stage;
```

Investigate failed jobs, repeated dispatch failures and overdue work. Check owner configuration, token validity, network, file permissions and free space. A pending owner decision can hold later invoices. Worker failures retry after 30, 60, 120 and 240 seconds. The fifth failed attempt stops automatic retries. Reconcile send status before replaying any work. A remote acceptance followed by a local crash can produce duplicate notifications. Preserve deduplication and approval records.

If credentials may have leaked, stop affected traffic, revoke and replace the credentials, restrict access to affected logs, restart both processes and verify with a controlled test. Record incident times and counts without copying sensitive values.

## Backup and recovery

1. Pause inbound traffic and stop the worker and all ledger writers. Record the shutdown time and retain the previous deployment and data for rollback.
2. Use SQLite backup for both data/malekesa.db and data/whatsapp_messages.db into a fresh restricted directory. Copy private/downloads from the same paused interval. Record file hashes and the release version. Store credentials separately.
3. Restore both snapshots and downloads to a clean isolated host with outbound messaging disabled. Keep the original absolute download paths or remap media_jobs.path in the restored copy after checking the old and new roots. Check each saved file against its SHA-256 filename.
4. On both restored databases require `PRAGMA integrity_check` to return only `ok` and `PRAGMA foreign_key_check` to return no rows. Compare report totals, pending decisions and queue counts with the backup record. Stop on any mismatch.
5. Reconcile events after the backup cutoff and uncertain outgoing deliveries. Keep the old worker offline. Start one restored worker after reconciliation, allow up to 300 seconds for expired leases, then restart the webhook. Verify queue progress and a controlled report request before reopening traffic.
6. Record elapsed time, missing events and reconciliation outcomes. If checks fail, keep traffic paused and restore the prior verified release and matching snapshot together.

## Repeatable offline drill

Run `.venv\Scripts\pytest.exe -q tests/test_recovery_drill.py` from the repository root. It creates temporary databases and a PNG, restores to a different directory, checks integrity and hashes, compares a weekly report, resumes a leased job and verifies replay produces only one simulated notification. No production data or Meta delivery is required. A passing drill does not verify the production backup or host.
