# Phase 4 deployment plan

The selected target is a controlled local demonstration on the existing WSL2 host. Run the exact approved application in production mode with one same-origin HTTPS gateway, the full catalogue and the read-only frozen model. The earlier EC2 sizing notes informed the feasibility comparison. A cloud host would require a separate authorization, pricing and capacity review. [Architecture decision](phase4_architecture_decision.md), [provider limits](phase4_free_hosting_comparison.md)

| Gate | Required evidence |
| --- | --- |
| Source | Checked-out approved commit, passing GitHub Actions, Phase 3 freeze comparison and pinned model manifest. |
| Preparation | Verified private Notebook 08 payloads, Docker Compose configuration with only loopback ports, private env and TLS, fresh demo database and separate archive. |
| Startup | Five Prisma migrations, full catalogue and matching fingerprints, Redis persistence, model readiness and trusted HTTPS. |
| Acceptance | Browser and API smoke, controlled workloads, queue recovery, backup restoration and rollback evidence. |
| Access | Loopback by default. A viewer window requires explicit approval and a tested outer gateway, provider quota, local policy and rights checks. |
| Rollback | Previous Git commit and image references, intact volumes, compatible schema, HTTPS and API smoke after switching. |

Start with the [production runbook](production_runbook.md) and the [backup and recovery guide](backup_and_recovery.md). The GitHub workflow builds and tests approved source. The operator stages private files and runs Compose locally with the accepted commit. No GitHub workflow provisions a provider or transfers the private bundle.

The expected recurring third-party charge is ₹0. The host must be awake for demonstrations and local electricity and internet still apply. Prepare a recording and use it when live access cannot be authorized or the host is unavailable.
