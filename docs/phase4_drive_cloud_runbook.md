# Private Drive and cloud pilot runbook

These steps describe the authorized pilot after the owner clears Drive access, artifact rights and the VM. The checked-in cloud overlay publishes HTTPS and its redirect on VM loopback. Access the first pilot through restricted SSH forwarding. User-facing ingress and service launch require a separate exposure decision. [Feasibility and approval gates](phase4_cloud_feasibility_report.md)

## Prepare the two private files

Run the following on a Linux filesystem with enough space, using the reviewed source. Provide the validated Notebook 08 runtime directory, which contains `manifest.json` and the 18 approved files. The release assembler is described in [deployment preparation](deployment_preparation.md#local-cpu-release). The private ZIP already prepared on the original WSL validation host is at `/var/tmp/cinematch-drive-extension/release08.zip` and measured 5,523,292,397 bytes. The catalogue-only dump remains at `/var/tmp/cinematch-phase4-local/catalogue/database.dump`. The tool prints the byte count and the SHA-256 of each newly packed archive. ZIP metadata and file order can affect the ZIP hash, so pin the actual uploaded bytes.

```bash
umask 077
install -d -m 700 "$HOME/.local/share/cinematch-transfer"
python3 -m scripts.drive_artifacts verify-model /private/release08
python3 -m scripts.drive_artifacts pack-model /private/release08 \
  "$HOME/.local/share/cinematch-transfer/release08.zip"
bash scripts/demo_backup.sh export-catalogue SOURCE_PG_CONTAINER \
  "$HOME/.local/share/cinematch-transfer/catalogue"
wc -c "$HOME/.local/share/cinematch-transfer/catalogue/database.dump"
cat "$HOME/.local/share/cinematch-transfer/catalogue/checksum"
```

Use the catalogue-only `database.dump` from the approved export. Its five data tables carry the full catalogue and fingerprints. The restore allowlists those same five tables. The independently retained full database backup is a different archive intended for restricted recovery. Keep the trusted checksum values separate from the uploaded objects. [Database archive procedure](backup_and_recovery.md)

## Configure Drive after approval

1. Ask the owner to confirm the dataset terms, artwork rights, and authority to store these artifacts in the designated Drive. In the owner's Drive, create a restricted folder and upload the verified ZIP and the catalogue-only dump. Leave general link access restricted. Keep the model and backup in independent files.
2. Select an approved Google Cloud project for Drive API access and enable the Google Drive API on the default, no-billing Standard tier. Use the same existing account storage allowance. Keep Scaled tier, billing links and automatic plan upgrades disabled for this project. [Enable an API](https://support.google.com/googleapi/answer/6158841), [Drive quotas](https://developers.google.com/workspace/drive/api/guides/quotas)
3. As the owner, record each file ID and list its Drive revisions using the official `revisions.list` method. Pin the exact uploaded binary revision using `revisions.update` with `{"keepForever":true}`. Check its metadata before giving the reader access. Drive retains a limited number of kept binary revisions and they consume storage. [Manage revisions](https://developers.google.com/workspace/drive/api/guides/manage-revisions), [Get a revision](https://developers.google.com/workspace/drive/api/reference/rest/v3/revisions/get)
4. Use a dedicated reader identity with access to the two items. Prefer a dedicated approved user with an OAuth desktop client and read-only Drive consent. Use a service account only when the organization's policies allow its access and key handling. Share the files explicitly with that identity, and verify `capabilities.canReadRevisions` and `capabilities.canDownload` with `files.get`. If the reader's role cannot access kept revisions, use an approved owner-controlled OAuth identity on a dedicated Drive instead of widening folder permissions. Leave domain-wide delegation disabled. [Drive scopes](https://developers.google.com/workspace/drive/api/guides/api-specific-auth), [Authenticated downloads](https://developers.google.com/workspace/drive/api/guides/manage-downloads)
5. For user OAuth, configure a Desktop OAuth client and the designated consent user. On an approved workstation, put the client JSON in a private directory. With the Google Cloud CLI, use `gcloud auth application-default login --client-id-file PRIVATE_DESKTOP_CLIENT.json --scopes https://www.googleapis.com/auth/drive.readonly`. To avoid changing the operator's general CLI credentials, set `CLOUDSDK_CONFIG` to a dedicated private directory first. Use the authorized-user JSON created by the CLI. External OAuth apps in Testing generally issue seven-day refresh tokens for Drive access. Track renewal or arrange an approved published/internal consent configuration. For a service account, use a restricted JSON credential only under the approved identity policy, then rotate or remove access when the pilot ends. Transfer the credential over the operator's approved private channel. [ADC with non-Cloud scopes](https://cloud.google.com/docs/authentication/application-default-credentials#personal), [OAuth token lifetime](https://developers.google.com/identity/protocols/oauth2#expiration)
6. Copy [the placeholder JSON](../infrastructure/drive-artifacts.example.json) to a private file such as `drive-artifacts.private.json`. Set the absolute credential filename, file and revision IDs, exact byte counts and independently trusted SHA-256 values. Use mode `0600` for both JSONs. Keep neither file in Git or in workflow secrets. The application containers receive the local read-only artifact mount. Drive tokens belong to the host staging process.

## Stage an approved VM

1. Obtain approval for the trust boundary, provider, region and account verification. For the Oracle candidate, check A1 capacity in the tenancy home region before committing to it. Select `VM.Standard.A1.Flex` with 2 OCPUs, 12 GB RAM and an Always Free eligible Ubuntu ARM64 image. Use a 60–80 GB boot volume within the shared 200 GB entitlement and keep the paid upgrade disabled. Confirm all resources and any IPv4 assignment are covered by the tenancy before clicking Create. A temporary card authorization hold may apply. [Oracle Always Free](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm), [Oracle enrollment FAQ](https://www.oracle.com/cloud/free/faq/)
2. Use SSH key authentication, restrict port 22 to the operator's network and deny application inbound ports at both the cloud firewall and VM. Install Docker Engine with Compose v2 supporting `!override`, Bash, Python, curl and OpenSSL. Pin the reviewed Git checkout. Verify `uname -m`, `docker info`, the actual free disk on the Docker volume filesystem and the model-cache disk. Use persistent storage with working Linux permissions and real file locks. Confirm no alternate Docker context targets a different host.
3. Prepare the private Compose env using [.env.demo.example](../.env.demo.example). Leave `CM_HOST=localhost`, `PUBLIC_BIND=127.0.0.1` and `ALLOWED_ORIGINS=https://localhost:8443`. Set `ARTIFACT_DIR` to the absolute `CACHE/model/current` path and `TLS_DIR` to the private directory with the `localhost` cert and key. Use separate random PostgreSQL and JWT credentials and retain production reset email's disabled state. Create the cache and configuration directories as mode `0700`. The Compose overlay uses its own project and persistent Postgres and Redis volumes.
4. In an isolated host virtual environment install the staging requirements. Select `linux/arm64` on the candidate ARM host or `linux/amd64` on an approved x86-64 host. Build first and make sure the native imports pass. Stage both immutable revisions, then migrate and restore the catalogue to the fresh pilot database.

```bash
umask 077
install -d -m 700 /private/cinematch/cache
python3 -m venv /private/cinematch/drive-env
/private/cinematch/drive-env/bin/python -m pip install -r scripts/drive-requirements.txt
export CINEMATCH_DRIVE_PYTHON=/private/cinematch/drive-env/bin/python
private_env=/private/cinematch/pilot.env
drive_config=/private/cinematch/drive-artifacts.private.json
cache=/private/cinematch/cache
target=linux/arm64
bash scripts/cloud.sh "$private_env" "$target" "$cache" config
bash scripts/cloud.sh "$private_env" "$target" "$cache" build
bash scripts/cloud.sh "$private_env" "$target" "$cache" stage "$drive_config"
bash scripts/cloud.sh "$private_env" "$target" "$cache" init-db
```

Validate the contents, both fingerprints and valid indexes. Test the five migrations and catalogue query plans and confirm persisted data after restarting PostgreSQL. If a restore is interrupted, investigate the fresh target before retrying. Keep any earlier validated volumes. [Recovery](backup_and_recovery.md)

## Validate the target before opening access

1. Run the full historical replay in the native ML image, with the approved private fixture inputs mounted separately read-only and with container networking disabled. Follow the command shape in the [release replay instructions](deployment_preparation.md#local-cpu-release). Use the same source/artifact checks, 5,000 IDs and rank order and score tolerances. Stop the live inference container before the offline replay. Reject the candidate if any rank, score or metric fails.
2. Start the isolated stack. The launcher verifies the local model, checks the catalogue, waits for the worker's built-in warm-up and verifies HTTPS readiness. `up` optionally accepts the Drive config to recover a missing model. Ordinary `up` and Compose service restarts use the persistent local model and can run without Drive access.

```bash
bash scripts/cloud.sh "$private_env" "$target" "$cache" up
bash scripts/cloud.sh "$private_env" "$target" "$cache" status
```

3. Use `ssh -N -L 8443:127.0.0.1:8443 OPERATOR@APPROVED_VM` from an approved client. Trust a copy of the pilot's public CA certificate in the test profile and open `https://localhost:8443/`. Verify app auth, private watchlist isolation, cookies, API deadlines, queue jobs and graceful recovery. Measure actual transfer, readiness, RSS, total RAM, swap, disk and four-client P50/P95/P99 before accepting the VM. Public ARM CI starts no service from the private bundle and supplies no target-VM benchmark.
4. Public exposure additionally needs the owner's authorization, data and artwork rights, disposition of the Python and Node dependency advisories in the [security review](phase4_cloud_feasibility_report.md#verification-and-model-integrity), an approved audience and a same-origin gateway with valid hostname/IP TLS and enforced access controls. Keep app, DB, Redis and ML ingress private. A free IP certificate is a possible future design if an assigned address and automated short-lived certificate renewal are approved. The pilot overlay stays loopback-only. [Gateway controls](production_runbook.md#controlled-remote-window), [Let's Encrypt IP certificate policy](https://letsencrypt.org/2026/01/15/6day-and-ip-general-availability)
5. Stop with `bash scripts/cloud.sh "$private_env" "$target" "$cache" stop`. Keep named volumes and the validated release. If the vendor reclaims the VM, repeat verified staging on approved infrastructure using the retained private artifacts rather than hosting a temporary process on a CI runner.
