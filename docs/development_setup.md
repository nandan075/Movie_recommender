# Running CineMatch Phase 1

For the verified Ubuntu Docker Engine installation on Windows, follow [Docker verification](phase1_docker_verification.md). Compose now serves the production React build through Nginx. Change VITE_API_BASE_URL at build time and rebuild the frontend after source or URL changes. The native Vite workflow below still supports hot reload. To use production NestJS settings, set NODE_ENV=production in the active environment. Swagger is disabled in that mode.

Use the repository root in PowerShell. Install Node 22.13+ in the 22 LTS line, npm 10 or 11, Python 3.13 and Docker Desktop with Compose v2. Alternatively use native PostgreSQL 17. Keep the existing ML environment separate. Linux users can substitute python3.13, .venv/bin/python, npm, cd, cp and export. The Python test runner supports both platforms.

## Local configuration

The following commands create a fresh private development password and keep existing files intact.

```powershell
if (!(Test-Path .env)) {
  $password = [guid]::NewGuid().ToString("N")
  (Get-Content .env.example -Raw).Replace("change_this_local_password", $password) | Set-Content -Encoding ascii .env
}
if (!(Test-Path .venv)) { python -m venv .venv }
.\.venv\Scripts\python.exe -m pip install -r ml-service/requirements.txt
```

If your isolated environment was created with uv and has no pip, use `uv pip install -r ml-service/requirements.txt` instead. The Python lock was generated with uv pip compile --universal. The original ML requirements remain separate. No environment file belongs in Git.

| Variable | Meaning |
| --- | --- |
| POSTGRES_USER, POSTGRES_PASSWORD, POSTGRES_DB, POSTGRES_PORT | Initial local database credentials and mapped port. Changing these does not rotate a password already in a volume. Use URL-safe local values. |
| DATABASE_URL | Host-side PostgreSQL URL for Prisma and the importer. Keep it consistent with the fields above. Compose injects an internal URL using db on port 5432. |
| NODE_ENV, PORT, ALLOWED_ORIGINS | Backend environment, mapped port and comma-separated exact browser origins without trailing slashes. |
| VITE_API_BASE_URL | Browser-visible NestJS URL including /api/v1. Vite reads the root .env. Never store secrets in VITE_ variables. |
| ML_SERVICE_URL, ML_PORT | Local service URL and host port. Compose supplies http://ml:8000 internally. The inference client sends read-only POST requests to this service. |
| ML_TIMEOUT_MS, MAX_TOP_K | Per-attempt NestJS deadline (50 to 30000 ms, default 2500) and shared result cap (1 to 50, default 50). Keep the cap at least 10 for default requests and 6 for the preview. |
| APP_ENV, LOG_LEVEL | FastAPI environment and shared logging level. Choose debug, log, warn or error. |
| ARTIFACT_DIR, LOAD_MODEL | Read-only host mount and opt-in loading. Default false. For a reviewed release, point to the actual final folder and rebuild the optional ML image with LOAD_MODEL=true. |

## Docker Desktop workflow

```powershell
docker compose config --quiet
docker compose up -d --wait db
docker compose build
docker compose run --rm backend npm run generate
docker compose run --rm backend npm run migrate
docker compose run --rm backend npm run seed
docker compose up -d --wait
docker compose ps
.\.venv\Scripts\python.exe scripts/health.py
```

The backend image already generates Prisma during build. Startup applies committed migrations before listening. The explicit one-off commands are useful for verifying the workflow. Seed inserts three genres only. The frontend stays empty until a catalogue is imported.

```powershell
.\.venv\Scripts\python.exe scripts/catalog.py artifacts/01_preprocessing --report reports/local/first.json
.\.venv\Scripts\python.exe scripts/catalog.py artifacts/01_preprocessing --report reports/local/repeat.json
docker compose exec db psql -U cinematch -d cinematch
```

In psql, run `SELECT count(*) FROM "Movie";` and `SELECT "canonicalId", title FROM "Movie" ORDER BY "canonicalId" LIMIT 6;`. Exit with `\q`. Adjust user and database if customized. Open [React](http://localhost:5173), [NestJS Swagger](http://localhost:3000/docs), [movie inspection](http://localhost:3000/api/v1/movies?limit=6), [FastAPI](http://localhost:8000/docs) and [model info](http://localhost:8000/model/info). Model readiness returns 503 until a real model is loaded. Docker checks ML liveness when disabled and readiness when enabled. A healthy disabled container has no model.

Verify persistence by running `docker compose restart db`, waiting for health and checking the same row count again. Run `docker compose down` to stop without removing the database volume. Avoid volume deletion and database resets. The separate test service uses temporary storage.

## Native workflow

Use a local PostgreSQL database matching .env or start only the Compose db service. Do not run the containerized apps on the same ports. Install npm dependencies in their package folders.

```powershell
$env:DATABASE_URL = ((Get-Content .env | Where-Object { $_ -match '^DATABASE_URL=' }) -replace '^DATABASE_URL=', '')
Push-Location backend
npm.cmd ci
npm.cmd run generate
npm.cmd run migrate
npm.cmd run seed
Pop-Location
Push-Location frontend
npm.cmd ci
Pop-Location
```

Run the same import commands shown above. Use three separate terminals from the repository root.

```powershell
Set-Location backend
npm.cmd run dev
```

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir ml-service --host 127.0.0.1 --port 8000 --no-access-log
```

```powershell
Set-Location frontend
npm.cmd run dev
```

Stop native processes with Ctrl+C. Prisma Studio is available via `npx.cmd prisma studio` in backend with DATABASE_URL set. Use `npx.cmd prisma migrate dev --name describe_change` only in a development database for schema changes. Review SQL before applying. Deployment uses `npm.cmd run migrate`.

## Reproduce all tests

Install the two npm projects above. Build the synthetic inputs with the original ML environment, or use an existing verified fixture. Never pass an existing directory as pytest's basetemp. This example allocates a unique path. The ML install can be large. The tests use a fixture encoder without downloading a model.

```powershell
if (!(Test-Path artifacts/ml-tests)) { python -m venv artifacts/ml-tests }
.\artifacts\ml-tests\Scripts\python.exe -m pip install -r requirements.txt
$base = "artifacts/check-$([guid]::NewGuid().ToString('N'))"
.\artifacts\ml-tests\Scripts\python.exe -m pytest tests -q --basetemp $base
$env:TEST_CATALOG = (Resolve-Path "$base/cinematch0/working/01_preprocessing").Path
```

The test runner needs the entire sibling 08_final_models smoke output. Use a dedicated disposable database ending in _test. The test Compose project is independent of the development volume.

```powershell
$env:TEST_PG_PASSWORD = [guid]::NewGuid().ToString("N")
$env:TEST_DATABASE_URL = "postgresql://fixture:$($env:TEST_PG_PASSWORD)@127.0.0.1:55439/cinematch_test"
docker compose -f infrastructure/compose.test.yml up -d --wait
.\.venv\Scripts\python.exe scripts/check.py
.\.venv\Scripts\python.exe scripts/plans.py
docker compose -f infrastructure/compose.test.yml down
```

The runner generates Prisma, deploys the schema, tests the fixture import, and runs ESLint, TypeScript checking, builds, Jest, Vitest, Ruff and FastAPI Pytest. Use `npm.cmd run format` in each Node project and `.venv\Scripts\ruff.exe format scripts ml-service` for Python. Run the existing ML tests separately as above. The temporary database is discarded on shutdown.

## Full release checks

Follow [the pinned CPU workflow](deployment_preparation.md#local-cpu-release) with original exports. The [current report](phase1_completion_report.md#j-final-verdict-and-independent-verification) gives the exact startup and verification commands. Stop duplicate app processes before changing modes. Only the database needs to stay up during import. Changes to LOAD_MODEL require rebuilding the ML image. Keep host CLI paths and the Compose bind mount aligned.

With a running development stack and a dedicated 36-row test database, use `python scripts/benchmark.py --fixture --report reports/local/fixture.json` in the service environment and `node scripts/browser-smoke.mjs --pending` to check degraded behaviour. Set DATABASE_URL and the host URLs to that test stack. Use a separate Compose project and ports if the development database is running. The default checks omit both flags and require live predictions. Set CHROME_PATH if Chrome is outside the default Windows installation, and UI_URL if Vite is outside localhost port 5173.
