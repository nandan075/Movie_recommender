# Phase 1 Docker verification

## Host and setup

Ubuntu reported 7,531 MiB total RAM and 2,048 MiB swap. The VM returned memory to Windows after stopping inference. We retained the existing memory cap, swap and reclamation settings. No .wslconfig edit or system reboot was needed. Avoid parallel model processes and run replay separately. See [observed memory pressure](phase1_performance_benchmark.md).

The acceptance host ran Windows, Ubuntu 26.04 under WSL2 2.7.11.0, an AMD Ryzen 7 170 with 8 cores and 16 logical processors, and about 15.19 GiB usable physical RAM. Firmware virtualization was enabled. Windows had about 284 GiB free on C at audit. There was no Docker Desktop installation or running WSL engine. Ubuntu's signed packages installed Docker Engine 29.1.3, Compose 2.40.3, Buildx 0.30.1, containerd, runc, iptables and supporting libraries. The engine uses overlayfs and cgroup v2. Installation enabled systemd units in Ubuntu. Docker access uses sudo. No Windows administrator changes, Docker group grant or public daemon socket were needed.

The following commands run in Ubuntu, from the repository root. Start Ubuntu from PowerShell with `wsl.exe -d Ubuntu`. On this laptop the project is under `/mnt/c/Users/saina/Desktop/Movie_recommender`. Keep the WSL terminal open for the duration of a run.

```bash
# Once on a new Ubuntu installation
sudo apt-get install --no-install-recommends docker.io docker-buildx docker-compose-v2
sudo systemctl start docker
sudo docker version
sudo docker compose version
free -m

# First-time configuration preserves any existing private environment file.
umask 077
mkdir -p ~/.config/cinematch
envfile="$HOME/.config/cinematch/phase1.env"
if [ ! -e "$envfile" ]; then
  printf 'POSTGRES_PASSWORD=%s\nLOAD_MODEL=true\nARTIFACT_DIR=./artifacts/final\nNODE_ENV=production\nAPP_ENV=production\n' "$(openssl rand -hex 24)" > "$envfile"
fi
dc() { sudo docker compose --env-file "$envfile" -p cinematch "$@"; }
dc config --quiet
dc build
```

This is the existing local credential location. Keep it private. Replacing the password in a file does not rotate the password inside a populated volume. Keep shell overrides consistent with the file. To change the browser-visible API URL set VITE_API_BASE_URL and ALLOWED_ORIGINS and rebuild the frontend. The default origin is http://localhost:5173. The API listens on host port 3000, internal Python on 8000 and PostgreSQL on 5432. Ports are published on loopback. Compose resolves `db` and `ml` by service name. Clients outside Docker use the host addresses. The frontend container serves compiled static assets. Only NestJS handles browser API requests.

## Prepare once or reuse existing data

Use the [release instructions](deployment_preparation.md#local-cpu-release) to verify and assemble a new private bundle if missing. The current machine already has the reviewed bundle under `artifacts/final` and original inputs under `artifacts/inputs08`. The root build context only permits application code and requirements. The model directory mounts read-only at /models. The project uses a separate named volume `cinematch_catalog`. Keep the existing native catalogue separate and stop native application listeners before reusing the same ports.

```bash
dc up -d --wait db
dc run --rm --no-deps backend npm run migrate
dc exec -T db psql -U cinematch -d cinematch -c 'SELECT count(*) FROM "Movie"'
```

Only for a new database or an intentional rerun of the same snapshot, use the following. The acceptance import used a temporary build of the same service dependency layer while the CPU wheels downloaded. The fully built ML image has the same importer dependencies. The command overrides its entrypoint command, so it does not start another model.

```bash
export DATABASE_URL="postgresql://cinematch:$(sed -n 's/^POSTGRES_PASSWORD=//p' "$envfile")@db:5432/cinematch"
mkdir -p reports/local
sudo --preserve-env=DATABASE_URL docker run --rm --network cinematch_default \
  -e DATABASE_URL -e 'PGOPTIONS=-c enable_hashjoin=off -c enable_mergejoin=off -c jit=off' \
  -v "$PWD/scripts:/app/scripts:ro" -v "$PWD/artifacts/inputs08/01_preprocessing:/input:ro" \
  -v "$PWD/reports/local:/out" cinematch-ml python scripts/catalog.py /input \
  --batch-size 4000 --report /out/import.json
unset DATABASE_URL
```

### Optional faster mount

This host now uses a private copy inside Ubuntu. The original assembled bundle and input archives remain in Windows. The first copy took about 89 seconds and requires another 5.14 GiB of disk space. The model loaded in 66.64 seconds on this first Linux run versus 161.08 seconds from /mnt/c. Cache state, host load and swap activity vary. Use the Windows path above if storage is limited. Never overwrite a live release.

For a fresh setup only, run as the Ubuntu user from the project root with the shell function and private settings above.

```bash
cache="$HOME/.local/share/cinematch"
( set -e
  umask 077
  mkdir -p "$cache"
  test "$(stat -c %a "$cache")" = 700
  test ! -e "$cache/release08"
  umask 022
  cp -R --no-preserve=mode,ownership artifacts/final "$cache/release08"
  cmp artifacts/final/manifest.json "$cache/release08/manifest.json"
  sed -i "s|^ARTIFACT_DIR=.*|ARTIFACT_DIR=$cache/release08|" "$envfile"
)
```

Use `dc up` after changing a mount. The service pins the canonical manifest and verifies payloads. Keep the private parent at mode 0700 and the environment file at 0600. The unprivileged service user needs read access inside the mount. To switch back, set ARTIFACT_DIR to ./artifacts/final in the same file and recreate the ML container.

## Replay and start

The offline test uses the deployed image with its default command replaced. The historical cohorts need time cutoffs and trained user IDs unavailable in the public HTTP API. Stop the online engine before replay. The release CLI validates inputs and every deployment artifact. Temporary extraction uses the container's writable scratch directory.

```bash
dc stop
dc run --rm --no-deps -v "$PWD/scripts:/app/scripts:ro" \
  -v "$PWD/artifacts/inputs08:/inputs:ro" ml \
  python -m scripts.release08 replay --inputs /inputs --dest /models
dc up -d --wait --wait-timeout 480
dc ps
curl -fsS http://127.0.0.1:8000/model/info
curl -fsS http://127.0.0.1:8000/health/ready
curl -fsS http://127.0.0.1:3000/api/v1/health/ready
dc exec -T db psql -U cinematch -d cinematch -c 'SELECT count(*),min("canonicalId"),max("canonicalId") FROM "Movie"'
```

Open [CineMatch](http://localhost:5173) on Windows. Use `node scripts/browser-smoke.mjs` in PowerShell for Chrome automation. For an outage test run `dc stop ml` in Ubuntu and `node scripts/browser-smoke.mjs --pending` on Windows. Restore with `dc start ml` and wait for readiness. See [performance and monitoring](phase1_performance_benchmark.md) for host commands.

## Troubleshooting and recovery

- During model loading Uvicorn's lifespan is initializing. A socket can be unavailable until startup finishes. The worker now runs one similar and one personal prediction during startup. The model info endpoint reports load_ms and warmup_ms separately. The startup_ms measurement includes both. With loading enabled, Compose requires /health/ready. A missing or invalid release leaves liveness available and returns 503 for readiness and predictions. Verify the mount, exact digest and matching release. Never bypass the pin.
- NestJS readiness covers PostgreSQL. Search and details remain available during inference outages. A database outage should produce a failed readiness probe. Check `dc logs --tail 40 backend ml db`, migrations and the snapshot count. Never publish credentials in troubleshooting logs.
- If port forwarding fails, verify `dc ps` and test loopback in both Ubuntu and Windows. Start WSL before relying on its daemon. Do not run two competing Docker engines on the same ports.
- Monitor `free -m`, `vmstat 1` and `sudo docker stats`. Stop extra engines and large builds before increasing concurrency. Disk page cache is reclaimable. Sustained swap I/O, timeouts and rising post-warm-up RSS warrant investigation.
- Stop cleanly with `dc stop`. Use `dc start` to resume unchanged containers. This installation lacks the wait flag on start. Use `dc ps` until all four services are healthy, then repeat the readiness and count checks. The same checks apply to `dc restart`. Use `dc up -d --build --wait --wait-timeout 480` after source changes. Ordinary `dc down` retains named volumes. Avoid the volume deletion option.
