# Phase 4 resource audit

Measured 29 December 2026 on the existing x86-64 Windows laptop using Ubuntu WSL2, Docker Compose, PostgreSQL 17 and a single Linux CPU model worker. Samples use Docker cgroup working set (memory charged minus inactive file cache) and CPU time. 100% CPU denotes one fully used core. Idle and workload memory figures are per service, so their individual peaks need not occur together. Startup used 147 Linux samples and the timed benchmark used 15. [Workload and comparison](production_performance_report.md)

| Service | Idle median / benchmark peak MiB | Benchmark mean / peak CPU | Startup estimate | Storage and deployment requirements |
| --- | ---: | ---: | --- | --- |
| React static Nginx | 9.80 / 10.98 | 0.13% / 1.66% | First ready check after about 10 s | 28,909,470 bytes image size reported by Docker. 322,928 bytes of built files, including 322,515 bytes JS and CSS and 413 bytes HTML. Vite compiled in 1.60 s, with about 6.55 s elapsed at completion in the Docker build step. Only `VITE_API_BASE_URL=/api/v1` is required for the production bundle. |
| NestJS | 151.13 / 243.37 | 18.44% / 49.87% | About 9 s to the next dependency starting, including migration invocation and health check | 223,516,057 bytes reported image size. Prisma pool capped at five with a five-second pool timeout. One maintenance worker slot. Requires the private PostgreSQL and Redis service connections, JWT secret, matching HTTPS origin and inference deadline. |
| FastAPI | 5,717.51 / 6,359.20 | 14.62% / 61.77% | 93.22 s process readiness, including 84.78 s model load and 6.62 s built-in warm-up | 532,885,493 bytes reported image size plus exactly 5,523,289,381 bytes (5.14 GiB) of read-only model files. Actual ready process RSS 4,716.61 MiB and lifetime high-water RSS 6,311.41 MiB. Model startup consumed up to 323.79% CPU in one sample. One inference worker. |
| PostgreSQL | 107.25 / 116.58 | 2.83% / 12.08% | About 5 s to health; startup cgroup reached 278.26 MiB | 162,556,034 bytes reported image size and 1,559,631,539 bytes logical database during demo. WAL, temporary files and backup need extra storage. Three application connections observed after load, within the five-client Prisma pool and PostgreSQL max of 100. |
| Redis and BullMQ | 18.70 / 19.95 | 2.27% / 5.68% | About 5 s to health | 16,432,706 bytes reported image size. Redis resident size 6,762,496 bytes and idle allocator use about 2.19 MB. Redis and service memory differ by definition. 64 MB Redis maxmemory, 192 MiB container limit, append-only disk persistence and `noeviction`. |
| Nginx HTTPS gateway | 13.97 / 18.47 | 1.88% / 7.22% | First Compose health probe about 30 s after process start | 28,817,063 bytes reported image size. Read-only certificate/key mounts, loopback HTTP redirect and HTTPS. |

The six reported image sizes total **993,116,823 bytes** by `docker image inspect`. Image layers can be shared and Docker's disk figures use a different accounting basis. The entire local Docker store also held earlier test images, containers, caches and volumes. The model and logical SQL database account for about **7.08 GB**. The live PostgreSQL volume occupied 2,623,927,141 bytes including files beyond the logical database, and the Redis volume occupied 283,577 bytes. With the model directory, those three persistent paths totaled about **8.15 GB** before images, scratch or backups. Reserve at least 64–80 GiB of free host space if retaining private source ZIPs, image history, backups and a parallel restore. Actual install requirements depend on those inputs.

The tested laptop has 16 GB system RAM. WSL reported 7,531 MiB available to Linux before workload allocation and a 2,048 MiB swap area. Peak Windows used RAM was 15,331.57 MiB at startup. During the timed traffic WSL peaked at 5,944 MiB used, 2,047.33 MiB swap and zero new OOM kills. Windows sampled up to 28.8% host CPU during the timed benchmark and up to 42.4% during startup. The total staged startup took 156 s. A dedicated 4 vCPU, 16 GiB x86-64 machine with persistent disk is a realistic starting size for the same supervised load. The WSL results leave little Windows memory headroom. A long-running host or a multitasking demo would need its own capacity test.

## PostgreSQL storage and query plans

PostgreSQL reported 1,421,440,691 bytes on the Phase 3 source and 1,559,492,275 bytes after restoring the Phase 4 catalogue into a freshly migrated database. They are separate physical layouts with the same catalogue. The five Prisma migrations were retained.

| Relation measured on source | Heap bytes | Index bytes | Total bytes |
| --- | ---: | ---: | ---: |
| Movie | 532,078,592 | 534,364,160 | 1,066,442,752 |
| ExternalMovieId | 107,986,944 | 132,431,872 | 240,418,816 |
| MovieGenre | 46,530,560 | 57,761,792 | 104,292,352 |
| Genre | 16,384 | 32,768 | 49,152 |
| CatalogSnapshot | 8,192 | 16,384 | 24,576 |

The other application relations on the source were each below 100 KB in this sample. The source trigram title plan used `Movie_available_title_trgm` and reported 67.99 ms execution for the sampled text query. A popularity browse used `Movie_browse_popular` and reported 0.77 ms. Application gateway percentiles measured against the restored version are in the performance report. The catalogue-only backup measured 210,451,975 bytes. Growth is driven by catalogue refreshes, ratings, reviews, sessions, logs and retained backups. Short demo measurements do not estimate month-over-month growth. Leave space for a fresh restore and index rebuild even at the current catalogue size.

## Redis and jobs

The workload recorded 19 live cache keys in the post-test snapshot, averaging 2,806 bytes of serialized value, and seven queue keys using 7,596 bytes of Redis allocation before the deliberate queue probes. A sampled cache key had 98 seconds remaining. The idle sample recorded five Redis clients including the probe, one blocked worker client, and 62 commands over 31 seconds. During the 15-second, 339-request benchmark window the command counter increased by 1,020. Subtracting the observed idle baseline yields about 2.92 incremental local Redis commands per timed request, including overhead from setup and teardown. The maintenance job schedules at boot and every 15 minutes, with de-duplication for a 15-minute bucket and bounded retries. The targeted queue benchmark is in the performance report.

At the sampled idle rate a continuously running host would process roughly 173,000 commands per day or 5.18 million per 30-day month before user traffic. At 1,000 requests per day the same calculation gives roughly 176,000 per day or 5.27 million per 30 days. This is an estimate from a short local sample. Local counters include health and internal commands that a hosted provider may meter differently. They justify testing an actual provider's billing semantics before committing to a 500,000-command quota. Redis stayed local and the deployment has no vendor billing meter.
