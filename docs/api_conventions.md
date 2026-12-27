# Phase 1 API contract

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

The optional Phase 4 startup path in `ml-service/app/engine.py` imports the existing RecommendationEngine. Supply the same runtime source version, full dependencies, a read-only reviewed bundle and sufficient memory. Each worker loads an engine at startup. No recommendation calls are exposed in this phase.
