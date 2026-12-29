# Phase 4 deployment plan

## Prerequisites

- The approved Phase 3 merge commit or release, an x86-64 Linux EC2 instance, an EBS volume, a DNS name and a certificate for that name.
- Start planning with 4 vCPU, 16 GiB RAM and 80 GiB of encrypted persistent storage. This is a local-demo sizing estimate. Reserve disk for the 5.14 GiB model, images, database, backup, logs and a parallel restore. Budget more RAM if production traffic or simultaneous maintenance requires it.
- Limit public inbound rules to TCP 80 and 443. Use Systems Manager or restrict SSH to the operator IP. Restrict IAM access to the exact private artifact prefix and read-only restore objects. Direct DB, Redis, NestJS and FastAPI access stays private. [EC2 security group guidance](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/security-group-rules-reference.html)
- An approved PostgreSQL custom-format backup, the pinned Notebook 08 assembled bundle and its manifest, checksum evidence and exact upstream output versions. For reassembly follow the [artifact guide](deployment_preparation.md#local-cpu-release).
- Docker Engine and the Compose plugin installed on the server, with the EBS-backed data root mounted before Docker starts. A working backup path and a private secret-management method.

## Stage the host

1. Point DNS at the approved host and confirm SSH restrictions. Obtain TLS files and stage them under /srv/cinematch/tls as fullchain.pem and privkey.pem. Plan renewal and an Nginx reload after renewal. Keep the private key root-readable.
2. Place the exact assembled model in /srv/cinematch/model with read access for container UID 10001 and read-only bind mounting. Transfer the directory from its approved private source or from a restricted S3 prefix. Compare the manifest bytes and use the existing release checks. Do not download model files into the frontend build.
3. Check out the approved Git commit. Copy .env.production.example to /etc/cinematch/production.env with mode 0600. Set CM_HOST, ALLOWED_ORIGINS, TLS_DIR, ARTIFACT_DIR, database names, POSTGRES_PASSWORD, JWT_SECRET and PUBLIC_BIND. Generate JWT_SECRET with openssl rand -hex 32. Generate a separate random database password without URI special characters for the included Compose connection URL. For an initial production demo use JOB_CONCURRENCY=1. Keep the development mail sink disabled.
4. Review the environment without printing its interpolated contents. Build images before loading the model.

```bash
dc() { sudo docker compose --env-file /etc/cinematch/production.env -p cinematch -f docker-compose.yml -f infrastructure/compose.production.yml "$@"; }
dc config --quiet
dc build
dc run --rm --no-deps proxy nginx -t
```

## Backup, restore and verify before starting the API

Run the backup from the verified source PostgreSQL instance and store it in private encrypted storage. Use psql or pg_dump inside the source container so the client version matches PostgreSQL. The following examples use the variables from each container's environment.

```bash
umask 077
docker exec cinematch-phase2-db-1 sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc --no-owner --no-privileges' > cinematch.dump
sha256sum cinematch.dump > cinematch.dump.sha256
```

A source container with a different project name needs its actual container name. Run the target commands on a fresh instance against a new data volume. Keep the restored copy separate from the original validated catalogue and verify the checksum before using it. The backup contains user data if it includes application records. The preflight command assumes the example PostgreSQL user and database names. Substitute your names if they differ.

```bash
sha256sum -c cinematch.dump.sha256
dc up -d --wait db redis
test "$(dc exec -T db psql -U cinematch -d cinematch -Atc \"SELECT count(*) FROM pg_tables WHERE schemaname='public'\")" = 0
dc exec -T db sh -c 'pg_restore --exit-on-error --single-transaction --no-owner --no-privileges -U "$POSTGRES_USER" -d "$POSTGRES_DB"' < cinematch.dump
dc run --rm --no-deps backend npm run migrate
dc exec -T db sh -c 'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "SELECT count(*) FROM \"Movie\" WHERE available; SELECT * FROM \"CatalogSnapshot\";"'
```

Expect 1,538,596 available movies and both approved fingerprints. Compare them to the [accepted snapshot](phase1_final_acceptance.md#database-and-api). Confirm migrations and model payload SHA-256 values as described in the [CPU release guide](deployment_preparation.md#local-cpu-release). A catalogue-only backup needs the original verified import data if it is missing any required records. [PostgreSQL restore reference](https://www.postgresql.org/docs/17/app-pgrestore.html)

## Start and verify publicly

```bash
dc up -d --no-build --wait --wait-timeout 480
dc ps
curl --fail --show-error https://cinematch.example.org/api/v1/health/ready
dc exec -T ml python -c 'from urllib.request import urlopen; print(urlopen("http://127.0.0.1:8000/health/ready").read().decode())'
```

Ensure the model reports cinematch-08-ecc3331475380f9d. Validate HTTPS, redirects and secure refresh through the public origin. Check that only 80/443 are exposed publicly. Run the browser walkthrough including logout and collection privacy, and inspect logs and memory under a short mixed workload. Permit the readiness endpoint and use an admin session for queue inspection. Keep production reset disabled until a real mail adapter has been delivered and tested.

## Rollback

Save the prior image references, environment and Git commit. If activation fails, stop the new containers and retain their named volumes. Start the previous images with known-compatible database state. The new frontend and proxy require the Phase 3 API fields. Use the previous application and proxy configuration together. If a database restore is needed, restore the verified pre-cutover backup into a different volume and reconcile intervening writes before replacing traffic. Never remove volumes as a rollback shortcut. Keep the previous read-only model bundle available until all post-cutover checks pass.

Cloud provisioning, certificate issuance, backup transfer and DNS changes are manual Phase 4 tasks that require authorization and the user's AWS account. No paid resources are required for the local smoke test.
