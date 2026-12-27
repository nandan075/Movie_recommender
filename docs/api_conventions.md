# Phase 1 API contract

The production Compose UI serves static files. It sends requests to the browser-visible NestJS base URL configured at image build. Internal Docker hostnames belong only in server-side configuration. FastAPI reports separate load_ms, warmup_ms and total startup_ms in model information after the pinned worker warms both routes. During a model restart, treat refused connections and ML readiness 503 as temporarily unavailable. NestJS catalogue reads can continue if the database is healthy. See [recovery checks](phase1_docker_verification.md#troubleshooting-and-recovery).

The development frontend uses the configured NestJS base URL. Local NestJS Swagger is at [Docs](http://localhost:3000/docs) and the JSON specification is at [/docs-json](http://localhost:3000/docs-json). Swagger is disabled in production mode.

| GET path | Response |
| --- | --- |
| /api/v1/health/live | 200, status live. Process only. |
| /api/v1/health/ready | 200, status ready after reading Movie. 503 if PostgreSQL or the migration is unavailable. An empty table is ready. |
| /api/v1/movies?page=1&limit=6 | 200 with items, page, limit and hasMore. Defaults 1 and 12. Maximum page 10,000 and limit 50. Fetches one extra row and omits a total count. |
| /api/v1/movies/0 | 200 by canonical integer ID, including zero. 404 for missing or unavailable entries. |

Rows contain canonicalId, title, nullable year, language and overview, plus isIndian. Ordering is ascending canonical ID. These are inspection endpoints. Pagination deliberately limits deep scans. Unknown list fields, invalid integers, negative IDs and invalid bounds return 400. The internal SQL primary key is private. One example error body follows.

```json
{"statusCode":404,"message":"Movie unavailable","requestId":"preview-12"}
```

Both services accept an X-Request-ID with one to eighty ASCII letters, numbers, dots, underscores or hyphens. Otherwise a UUID is generated. The response echoes it, and request logs include status and the identifier. Do not place tokens or user data in correlation IDs. NestJS allows configured browser origins. The ML service is internal and needs no browser CORS grant.

FastAPI exposes [OpenAPI](http://localhost:8000/docs), GET /health/live, GET /health/ready and GET /model/info. The last two return status, ready and a nullable version. Model info remains HTTP 200. Readiness returns 503 for pending, missing or error. Only loading a verified non-smoke bundle can produce ready. The process health check stays independent. Logging does not include model inputs or exception payloads.

Title search uses `GET /api/v1/movies?q=star&limit=6&after=0`. The trimmed, case-insensitive literal substring must have 1 to 100 characters. Omit the cursor for the first page. When supplied, it replaces the page offset and excludes the specified canonical ID. Continue from the last displayed ID while hasMore is true.

## Read-only predictions

| NestJS POST | Example JSON body |
| --- | --- |
| `/api/v1/recommendations/similar` | `{"canonicalId":0,"limit":6}` |
| `/api/v1/recommendations/personal` | `{"history":[{"canonicalId":0,"rating":5,"timestamp":1700000000}],"limit":6}` |

Use integer canonical IDs from the same catalogue. Limit defaults to 10 and must be between 1 and MAX_TOP_K (up to 50). Supply at most 500 events in Unix seconds from zero through now. Ratings use half-star increments from 0.5 through 5. Latest timestamp wins for repeated movies. An explicit empty history uses popularity. Omitting history is invalid. Neither route accepts a training user ID.

HTTP 200 returns `{version, items}`. Each item includes the movie fields above, rank, score and strategy. Scores are ranking values, with no probability interpretation. An empty list is valid. Filtering unavailable titles may leave gaps in ranks. Bad bodies return 400, unknown movies 404, invalid upstream results 502, unavailable services or snapshot mismatch 503, and client deadline expiry 504. A dropped connection or upstream 502/504 can trigger one more attempt. Local timeouts and model readiness failures end the request.

Internal POST paths omit `/api/v1`, use `movie_id` in place of `canonicalId`, and return `movie_id, rank, score, strategy, model_version` per item plus version, catalogue_sha256 and preprocessing_sha256. Pydantic validation errors return 422. Successful NestJS Server-Timing values in milliseconds include ml (successful round trip), inference (inside ml) and enrich (database fetch and ID map). Model info adds policies, movie count, time to load, startup time and process memory when available.
