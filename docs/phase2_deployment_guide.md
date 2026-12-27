# Phase 2 deployment guide

## Local

Reuse the installed Ubuntu WSL2 engine. Keep the approved release read-only and run one inference worker. Keep a separate Compose project and verified copy of the Phase 1 database volume when validating the migration. Use the [Phase 1 runbook](phase1_docker_verification.md) for preparation and catalogue import.

Generate a private JWT secret with openssl rand -hex 32. Add it to the local env file, set the release mount and use approved origin http://localhost:5173. The base Compose file publishes loopback addresses for the API, UI, DB and ML. Redis stays internal. The HTTP profiles use COOKIE_SECURE=false only for local use. Use a unique Compose project when starting an isolated copy.

```bash
sudo docker compose --env-file ~/.config/cinematch/phase2.env -p cinematch-phase2 config --quiet
sudo docker compose --env-file ~/.config/cinematch/phase2.env -p cinematch-phase2 up --build -d --wait --wait-timeout 480
```

| Setting | Purpose |
| --- | --- |
| JWT_SECRET | Private random signing material, at least 48 characters |
| DATABASE_URL | PostgreSQL URL from secret storage, optional connection_limit and pool_timeout URL parameters |
| POSTGRES_PASSWORD | Local Compose database credential |
| REDIS_URL | Private Redis URL when running the API without Compose |
| ALLOWED_ORIGINS | Exact comma-separated frontend origins |
| COOKIE_SECURE | true for HTTPS, false for loopback-only development |
| TRUSTED_PROXY | Exact proxy addresses or CIDRs for IP budgets |
| DEV_MAIL_DIR | Private local reset mail sink for native development |
| WORKER_ENABLED, JOB_CONCURRENCY | Maintenance controls, default one worker slot |
| ARTIFACT_DIR, LOAD_MODEL | Verified bundle path and CPU worker loading switch |
| ML_TIMEOUT_MS, MAX_TOP_K | Upstream deadlines and limits |
| VITE_API_BASE_URL | Browser-facing API URL fixed when building |

When auth returns 503, check Redis connectivity and capacity. Read the backend and ML readiness separately. FastAPI may refuse connections while it loads. Stop unused services with Compose stop. Keep the persistent database and Redis volumes.

## Cloud preparation

Build the UI with an HTTPS API URL on Vercel. Use same-site custom domains for browser refresh cookies. Store secrets outside Git and inject them at task startup. Run NestJS and one FastAPI worker on a private ECS workload or EC2. Use private subnets and security groups between services, RDS and ElastiCache. The production Compose overlay removes local DB and ML published ports and requires HTTPS origins. The Nginx example shows TLS termination, bounded forwarding and sanitized forwarded headers. Configure TRUSTED_PROXY to its actual address. Use TLS, ACLs and least-privilege access for managed Redis and PostgreSQL, plus backups and migration review.

For S3, provision a private versioned prefix through infrastructure review. Grant the workload read access to the specific release only. Download to a private temporary directory with the AWS CLI and role credentials. Use `python -m scripts.release08` to verify the archive and assemble the bundle as in the Phase 1 deployment guide. The runtime validates the pinned deployment manifest, source and payload checksums at boot. Publish the verified directory atomically on the host and mount read-only. Record the object version and manifest digest with each deployment.

Send JSON logs and metrics to CloudWatch or an existing collector. The admin JSON endpoint offers local counters. A monitoring stack and cloud provisioning are optional future work. GitHub Actions builds and tests with synthetic fixtures and checks dependency advisories. Configure production deployment separately after approval.
