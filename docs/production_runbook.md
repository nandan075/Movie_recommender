# Production runbook for the local demo

Use Docker Engine with Compose v2 supporting `!override`, Bash, Python 3, curl and OpenSSL on Linux x86-64 or Ubuntu WSL2. Use the measured baseline in [resource audit](phase4_resource_audit.md) and preserve enough local free disk space for a second database during recovery. Run Compose as an authorized local user. Keep builds and offline replay separate from live inference on the laptop.

## Prepare and start

1. Check out the reviewed commit. Confirm CI passed. Assemble and verify the exact release with the private inputs in the [release procedure](deployment_preparation.md#local-cpu-release). Keep the model directory outside the repository or under ignored `artifacts/`.
2. Create a private directory on a Linux filesystem with mode `0700`. Copy [.env.demo.example](../.env.demo.example) there with mode `0600`. Fill the absolute artifact and TLS directories. Generate two independent values with `openssl rand -hex 32` and place them privately into `POSTGRES_PASSWORD` and `JWT_SECRET`. Keep `CM_HOST=localhost`, `PUBLIC_BIND=127.0.0.1` and the HTTPS origin consistent with the published port. Leave the auth limit at its default for demonstrations. The smoke and benchmark used a disposable private environment with a higher limit to cover many auth cases.
3. Issue a short-lived development certificate for `DNS:localhost`, with the Nginx filenames `fullchain.pem` and `privkey.pem`. For a private self-signed cert, use a dedicated browser profile that trusts the local cert, or install a local test CA into that profile. The health command trusts the explicit PEM and still verifies hostname. Keep the private key mode `0600`. The release requires the production overlay and a valid TLS pair.
4. Validate the environment and build the images. Prepare the database with migrations and restore the catalogue-only backup or perform the approved catalogue import. Follow [backup and recovery](backup_and_recovery.md).

```bash
envfile="$HOME/.config/cinematch/demo.env"
bash scripts/demo.sh "$envfile" config
bash scripts/demo.sh "$envfile" build
bash scripts/demo.sh "$envfile" prepare-db
bash scripts/demo_backup.sh restore-catalogue cinematch-phase4-db-1 /private/catalogue-archive
bash scripts/demo.sh "$envfile" up
bash scripts/demo.sh "$envfile" status
```

The launcher starts PostgreSQL and Redis, validates the full catalogue, waits up to eight minutes for the production model, then starts the API, frontend and gateway. Open `https://localhost:8443/` after readiness. `warm` starts or validates inference on its private network. `stop` gracefully stops the project without deleting volumes. The machine and forwarding must remain awake while serving.

## Observe and troubleshoot

| Signal | Command or surface | Action |
| --- | --- | --- |
| Local health | `bash scripts/demo.sh "$envfile" status` | Check each service and read readiness. Verify the certificate and hostname before inspecting the gateway. |
| Gateway errors and latency | Production proxy logs | Filter by request ID and status. Use the bounded benchmark on private demo data for latency percentiles. |
| Inference startup and latency | Internal `/model/info` and worker logs | Compare load, warm-up, version and RSS. Wait for ready. Retry a timed-out request once from the UI after the host settles. Avoid parallel builds and replay when memory is tight. |
| Backend, cache and queue | Authenticated admin metrics, Redis `INFO`, BullMQ job state | Check joined calls, misses, application errors and queue timings. Restore Redis before retrying sensitive account writes. The catalogue may work during Redis interruption. |
| Disk and memory | `docker system df`, `docker stats`, `free -m`, `df -h`; `scripts/resources.py` on Linux or Windows | Keep restoration headroom. A major swap burst signals low memory headroom. Stop unrelated workloads. Do not clear volumes to reclaim space during an incident. |
| PostgreSQL | `pg_isready`, `pg_stat_activity`, `pg_database_size`, `EXPLAIN (ANALYZE, BUFFERS)` | Confirm migration status and pool connections. Check the catalogue fingerprints after a restore. |
| Provider quotas | Operator checks the selected provider's dashboard before and during an approved session | Close a temporary endpoint at its planned end or before exhausting the allowance. Serve the recorded demo if availability is interrupted. |

For a targeted restart use the same project, env and three Compose files. Probe live and ready separately. Keep the existing DB and Redis volumes. [Recovery procedures](backup_and_recovery.md)

## Controlled remote window

1. Obtain explicit owner approval for audience, window, provider and permitted regions. Confirm data and artwork display terms and institutional or network policy. Start with a catalogue-only database and disposable demo accounts. Keep archives, credentials and the inference endpoint private.
2. If the owner chooses ngrok, create or use the developer's **free** account, leave billing disabled, and copy the agent credential directly into the private local agent configuration. Confirm current [Free limits](https://ngrok.com/docs/pricing-limits/free-plan-limits) and [OAuth](https://ngrok.com/docs/gateway/traffic-policy/actions/oauth) allowance in the dashboard. Use the assigned HTTPS host and a narrowly allowed viewer identity policy. CineMatch uses Bearer authorization for the API, so test a gateway session that uses its own cookie.
3. In a separate approved external-variant configuration, allow only that assigned host at the gateway and in NestJS origins. Keep all published bindings loopback. Configure the agent to forward only to the HTTPS gateway and validate the origin certificate and assigned host. Use an explicit CA and matching SAN rather than disabling upstream certificate checks. The checked-in demo launcher intentionally validates localhost. The external variant requires separate verification with the actual approved hostname. [ngrok agent endpoints](https://ngrok.com/docs/universal-gateway/agent-endpoints/)
4. From an external browser test authorized and unauthorized access, TLS, cookies, CSRF origins, auth renewal, a private collection and both recommendation routes. Confirm that PostgreSQL, Redis and inference are unreachable externally and that no personal data is visible. Share the URL after these checks. Stop the agent at the end and verify the endpoint no longer reaches the host.

A remote configuration and URL have not been activated. For an interview recording, use the local trusted profile and a disposable account. Capture homepage, search, details, a watchlist, personalized results and the cold-start fallback. Show the full catalogue count, model identity and the architecture briefly. Hide diagnostics with filesystem locations, emails and secrets. Delete the demo account afterward. Use the recording for users who cannot access the host.
