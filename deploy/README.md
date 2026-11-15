# Local PostgreSQL staging

Requires Docker Engine and the Docker Compose v2 plugin. It uses production security settings, a separate PostgreSQL database, internal Redis cache, persistent private uploads, local HTTPS and a Mailpit email sink. All payment and payout credentials are disabled; the internal backend network cannot reach external providers. It never reads the project's `.env` or mounts the working database/uploads.

```bash
.venv/bin/python scripts/prepare_staging.py
docker compose --env-file /dev/null -f compose.staging.yml build
docker compose --env-file /dev/null -f compose.staging.yml up -d postgres redis mailpit
docker compose --env-file /dev/null -f compose.staging.yml run --rm migrate
docker compose --env-file /dev/null -f compose.staging.yml up -d app proxy
docker compose --env-file /dev/null -f compose.staging.yml ps
docker compose --env-file /dev/null -f compose.staging.yml exec app python manage.py check --deploy
docker compose --env-file /dev/null -f compose.staging.yml exec app python manage.py check_cache
docker compose --env-file /dev/null -f compose.staging.yml exec app python manage.py createsuperuser
```

Open https://localhost:8443 and http://127.0.0.1:8025 for captured staging emails. Caddy generates a local CA, so your browser needs to trust that CA. Export the certificate and trust it using your OS/browser certificate manager:

```bash
docker compose --env-file /dev/null -f compose.staging.yml cp proxy:/data/caddy/pki/authorities/local/root.crt .local/staging/root.crt
curl --cacert .local/staging/root.crt https://localhost:8443/health/ready/
```

Do not disable certificate verification for general browsing. These localhost settings and local certificates are for this machine's staging only.

```bash
docker compose --env-file /dev/null -f compose.staging.yml logs --tail 100 app proxy
docker compose --env-file /dev/null -f compose.staging.yml stop
docker compose --env-file /dev/null -f compose.staging.yml start
```

Stopping retains all volumes. Avoid `down --volumes`: it deletes the staging database and uploads. The secret generator preserves an existing secret file; changing a database password after initialization also requires updating PostgreSQL itself.

Redis has no published host port, is isolated on the backend network and holds disposable cache entries only, capped at 128 MB with eviction. No wallet balance, permission, session or financial ledger depends on Redis persistence. Explore caches suggested creator IDs for 60 seconds and checks current database visibility on every read. Cache downtime falls back to database reads. Use TLS/authentication and a private network for an external managed Redis endpoint. Job queues will need a separately configured durable broker; this evictable cache instance must not be reused as that broker.

## Release procedure

For each release, stop app/proxy, back up the database and uploads, build the image, run the one-off migration service, then start app/proxy. Readiness returns 503 until shipped migrations are applied. Preserve a known-good image and verify that rollback code understands the migrated schema before attempting rollback. Do not undo applied migrations blindly.

## Staging backup restoration exercise

Stop app/proxy during the snapshot to keep database and uploads consistent. With postgres running:

```bash
mkdir -p .local/staging/backup
chmod 700 .local/staging/backup
docker compose --env-file /dev/null -f compose.staging.yml exec -T postgres pg_dump -U famscribe_staging -d famscribe_staging -Fc > .local/staging/backup/database.dump
docker compose --env-file /dev/null -f compose.staging.yml run --rm --no-deps --entrypoint tar app czf - -C /app private_media media > .local/staging/backup/uploads.tar.gz
chmod 600 .local/staging/backup/*
```

Restore into a **separate** Compose project (`-p famscribe-staging-restore`) with distinct generated secrets, no published ports, and separate volumes. Verify pg_restore succeeds, migration readiness, record counts and upload checksums before claiming recovery is verified. The local SQLite `backup_local` command deliberately refuses PostgreSQL/cloud configurations.

On 15 November 2026, a snapshot was restored into a unique scratch database and upload volume on this machine. All 36 public tables (217 rows, including migration/permission records) matched, and SHA-256 checksums matched for two disposable private/legacy upload probes. Scratch resources and source probes were removed, and app/proxy returned healthy. Private snapshots/report are in `.local/staging/validation/`. This verifies database/upload restoration; booting a full independent recovery stack remains separate. No production/demo account history was migrated into staging.

## Provider acceptance remains separate

Mailpit proves application email flows without delivering messages. Real SMTP delivery and Razorpay/RazorpayX sandbox callbacks require authorized accounts and test recipients. Prepare a separate external staging environment/network and review credentials/host settings when those accounts are available. Do not enable real payments in this local stack.
