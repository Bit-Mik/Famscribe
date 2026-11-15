# PostgreSQL, Redis and creator content

Updated 15 November 2026. PostgreSQL/Redis configuration and public suggestion caching are implemented; large-file direct uploads and managed video streaming below are the next development work. No cloud account, bucket or paid service has been provisioned.

## Recommended stack

| Data | Where to keep it | Why |
|---|---|---|
| Users, creators, memberships, purchases, wallet ledger, support, file metadata | Managed PostgreSQL near the application | Reliable transactions, row locking, constraints, backups and concurrent access; metadata includes object key, owner, size, checksum, status and access rule |
| Frequently requested public discovery IDs/results | Private Redis cache | Disposable results with short expiry; rebuild from PostgreSQL if unavailable |
| Images, ZIPs, PDFs, audio, original downloads | Private Cloudflare R2 Standard bucket | Existing project integration is S3-compatible; suitable for files fetched on demand; direct R2 egress has no bandwidth charge |
| Watchable videos | Cloudflare Stream with signed playback required | Managed encoding, adaptive playback and resumable creator uploads; avoids building a video-processing fleet |
| Identity verification documents | Separate private bucket/prefix and restricted operator access | Never expose them through public image/video delivery or discovery |

R2 is object storage, not a video transcoder. Stream would hold the playable video; optionally retain an original in R2 only if it serves a defined download/retention need. AWS S3 plus CloudFront is an alternative if AWS regional controls and broader processing services are the priority; compare transfer and video-processing charges before choosing. Put the application and PostgreSQL in the same region (an India region is a practical candidate for the initial audience), and measure storage/video delivery latency before final selection.

At current published R2 rates, Standard storage is $0.015/GB-month with 10 GB-month included, plus request charges; direct egress is free. Approximately 1,000 GB kept for a month is about $14.85 in storage after the allowance, before request costs/taxes. Stream has separate storage/delivery pricing. Fetching only when requested saves application memory and unnecessary reads, but storage still costs money while a file is retained. Use Standard for active content; Infrequent Access adds retrieval costs and minimum storage duration.

Sources: [R2 pricing](https://developers.cloudflare.com/r2/pricing/), [Stream overview](https://developers.cloudflare.com/stream/), [Stream private playback](https://developers.cloudflare.com/stream/viewing-videos/securing-your-stream/), [AWS multipart uploads](https://docs.aws.amazon.com/AmazonS3/latest/userguide/mpuoverview.html).

## Current limitations

The application currently accepts up to 50 MiB for post media, 100 MiB for product files and 10 MiB for profile/identity images/documents. File headers and image signatures are checked. Uploads larger than the 2 MiB in-memory threshold spool to a temporary file; that threshold is not the accepted file-size limit. Downloads/media are served with Django FileResponse through authorization routes. Even with the existing R2 backend, the app currently proxies file bytes. This can occupy app workers and disk/network time; simply changing the database or raising upload limits does not solve it. Header validation is not malware scanning. There is no multi-GB resumable upload or adaptive video pipeline yet.

## Large-file delivery implementation

1. Add a MediaAsset record and durable UploadSession with creator ownership, server-generated unique object key, declared type/size, checksum, quota reservation, exact post/product link and state: uploading → checking → ready or failed. Never trust a browser-supplied owner, bucket/key or ready flag.
2. For ZIPs/large files, issue short-lived presigned multipart upload permissions for that object. The browser uploads directly to R2/S3 in chunks, displays progress, retries failed parts and resumes the same upload. Django handles authorization and metadata, rather than the file bytes. Final completion is idempotent and verifies storage size/checksum against the session and server-side quota. Configure CORS narrowly and expire/abort incomplete uploads.
3. For videos, create a one-time direct Stream upload with signed playback required. Use tus for resumable upload, including files over Stream's 200 MB basic-upload limit. A verified webhook and reconciliation job confirm processing state. Playback stays unavailable until ready; a failed callback must not publish an incomplete asset. Keep any product download asset separate from video playback.
4. Use background workers for malware/type checks, bounded archive inspection, thumbnails and any own image conversion. Originals start in quarantine. Limit archive nesting/uncompressed size and do not automatically extract creator ZIPs onto app disks. Use a durable job table/outbox with idempotency, retries and operator visibility; keep its queue/broker separate from the evictable cache Redis instance.
5. On every protected open/download request, Django checks the current member, captured purchase, exact tier, access period, refunds and creator status from PostgreSQL. Then issue a short-lived scoped download/playback token. R2 or a CDN/edge gateway sends the bytes with Range support; Stream sends the adaptive video. Public thumbnails/previews can use a separate public CDN path. Private files never use a permanently public bucket URL. A token is temporary bearer access; for tighter revocation/sharing controls use an authenticated edge gateway. Signed URLs cannot prevent an authorized viewer copying received content.
6. Add creator quotas, per-file limits by content type, upload abandonment cleanup, checksum verification, retention policy and cost/processing alerts. Back up metadata and originals independently. Rehearse an object migration by copying and comparing checksums before switching database keys; retain current uploads during cutover.

Sources: [R2 presigned URLs](https://developers.cloudflare.com/r2/api/s3/presigned-urls/), [Stream resumable uploads](https://developers.cloudflare.com/stream/uploading-videos/resumable-uploads/).

## PostgreSQL cutover

Production already refuses SQLite, and compose.staging.yml already uses PostgreSQL 16. This task adds Redis to that stack. The existing project and demo SQLite databases remain unchanged until a verified data migration is ready.

1. Install/start Docker and Compose; start the separate staging PostgreSQL/Redis/Mailpit services. Build and migrate staging, run check --deploy and check_cache, and verify local HTTPS. Then run the full backend suite against PostgreSQL and test wallet/payout concurrent operations and retries. Starting a blank staging database is not a migration of existing data.
2. Snapshot the working SQLite database through its backup API and inventory/checksum private and legacy uploads. Record all existing model counts, primary keys, email identities, wallet allocations/balances, financial references and password hashes. Keep private exports/backups out of Git/logs.
3. Create an empty PostgreSQL rehearsal database, apply migrations, export/import Django data with an explicit handling plan for content types, permissions and sequences. Do not blindly mix imported accounts with preseeded staging users. Preserve account IDs, password hashes, references, timestamps and file keys; reset PostgreSQL sequences after import.
4. Compare every original record/field, run constraints/foreign-key checks and reconcile financial totals. Verify existing password/Google accounts, exact-tier purchases, private downloads, admin restrictions and wallet spending. Rehearse pg_dump/pg_restore into a second database.
5. Only after rehearsal passes, pause application writers/renewal workers, take a fresh final backup, migrate and compare again, then switch DB_ENGINE/connection settings and restart workers. Keep the original SQLite backup and uploads for recovery. Define how writes made after cutover would be recovered before declaring rollback safe.

Docker installation was attempted using the authorized CachyOS package manager, but sudo requires the owner's local administrator password. Install with sudo pacman -S --needed docker docker-compose and start with sudo systemctl start docker. Do not pass passwords through chat or scripts. Full PostgreSQL/Redis runtime verification and actual data cutover remain pending while those services are unavailable.

## Redis scope delivered now

REDIS_URL enables Django's RedisCache with bounded connection/read timeouts and JSON serialization. Explore caches only the first ten suggested creator IDs for 60 seconds without search-query keys; current visibility filters and fresh creator fields are rechecked against the database on each request. Cache failure falls back to ordinary database queries. Private content, user sessions, wallet balances, membership entitlements and financial locks are not cached. Model permission/access decisions therefore cannot stay granted because of an old Redis entry.

The staging Redis service exposes no host port, uses a 128 MiB memory cap and evicts expendable entries. check_cache writes/reads/deletes a unique temporary key for an actual connection check. CI is prepared to check SQLite/PostgreSQL with Redis and smoke-test the Docker stack; remote execution has not yet been verified.
