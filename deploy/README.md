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

## Hosted staging on Render

The [Render Blueprint](../render.yaml) runs one Gunicorn worker in Singapore on the Free plan, using the repository's Dockerfile. Create the Blueprint from the `staging` branch and review the Free plan before applying it. Render provides the app's `onrender.com` hostname and HTTPS.

1. In Neon, prepare an empty staging database in a separate branch. Apply Django migrations and create a staging admin locally over the **direct staging** connection. Keep the database owner credentials local.
2. Connect the FamScribe GitHub repository in Render and create a new Blueprint from `render.yaml`. Supply the staging application's **pooled** database URL as `DATABASE_URL`, and a random staging-only `SECRET_KEY` of at least 50 characters. Render generates the staging access password.
3. Check `/health/ready/` for HTTP 200. Open the homepage using the HTTP authentication username `staging` and the `STAGING_ACCESS_PASSWORD` shown in Render's service environment. Django sign-in still applies inside the preview.

Free web services lack a pre-deploy command. Apply new schema migrations locally to the staging database before manually deploying the matching revision. Keep production Neon, R2 and payment credentials out of the staging environment.

The preview uses an in-memory email backend. Until R2 is enabled, uploads live on Render's disposable filesystem and can be lost on restart. Payouts stay disabled. The preview accepts Razorpay test keys when configured. Provider webhooks are behind the preview password, so external callback acceptance is a separate step.

### Post video worker

The Docker launcher and managed local preview start `process_post_videos --watch` in a separate process. On Render the worker shares the web container's CPU, memory, and sleep schedule. PostgreSQL keeps queued work across restarts. Persistent upload storage keeps source files available when the instance is replaced. Apply the migrations before starting the release.

The creator dashboard shows the processing state and any upload error. A pending replacement keeps the current post visible. The worker generates a WebP poster when it can decode a frame and retries temporary failures up to three attempts. Run `python manage.py process_post_videos` to drain eligible jobs once, or use `--watch` on a standalone worker that shares the app's database and upload storage.

### Private Cloudflare R2 uploads

Create an empty private **Standard** bucket such as `famscribe-staging-private`. Issue **Object Read & Write** credentials scoped to that bucket. [Cloudflare R2 credentials](https://developers.cloudflare.com/r2/api/tokens/)

Set these values in the **famscribe-staging** Render environment and in a private staging release environment.

| Variable | Staging value |
| --- | --- |
| `USE_CLOUD_STORAGE` | `True` |
| `AWS_STORAGE_BUCKET_NAME` | The private staging bucket name |
| `AWS_S3_ENDPOINT_URL` | The account's HTTPS R2 S3 API endpoint |
| `AWS_ACCESS_KEY_ID` | The staging bucket token's access key ID |
| `AWS_SECRET_ACCESS_KEY` | The staging bucket token's secret access key |

Apply pending migrations with the direct staging Neon owner URL. Then load the pooled staging app URL as `DATABASE_URL`, the R2 values above, and the service's `SECRET_KEY`, `STAGING_ACCESS_PASSWORD`, and `RENDER_EXTERNAL_HOSTNAME` into your private release environment. Initialize the bucket budget from the checkout before deploying.

```bash
.venv/bin/python manage.py init_r2_budget --settings=famscribe_project.settings_render_staging
```

Save the environment and deploy the matching revision. Upload a sample file through Famscribe, restart the service, and verify that the authorized user can open it and a guest cannot. Re-upload any staging sample files you want to retain from the disposable filesystem.

The staging app caps storage at 500 MB and requests at 50,000 Class A and 500,000 Class B over a rolling 32-day window. Cloudflare applies its allowance across the account. [Cloudflare R2 pricing](https://developers.cloudflare.com/r2/pricing/)

### Auth0 Universal Login

Configure a **Regular Web Application** in Auth0 for staging. Use RS256 signing and **Client Secret (Post)** authentication. Enable the Google and email/password connections for the application.

| Auth0 setting | Value |
| --- | --- |
| Allowed Callback URLs | `https://staging.famscribe.in/creator/auth/auth0/callback/` |
| Allowed Logout URLs | `https://staging.famscribe.in/` |
| Allowed Web Origins (optional) | `https://staging.famscribe.in` |
| Application Login URI (optional) | `https://staging.famscribe.in/creator/auth/sign-in/` |

In **famscribe-staging → Environment** on Render, save and deploy `AUTH0_DOMAIN`, `AUTH0_CLIENT_ID`, and `AUTH0_CLIENT_SECRET` from the staging application. Enter the domain as a hostname. New Blueprints prompt for these values during setup. Add them in the Environment panel for an existing service. [Render environment variables](https://render.com/docs/configure-environment-variables)

Open the [staging sign-in page](https://staging.famscribe.in/creator/auth/sign-in/), enter the preview password, and verify Google and email/password sign-in and logout. Start on `staging.famscribe.in` so the same browser session is available when Auth0 returns to the callback.
