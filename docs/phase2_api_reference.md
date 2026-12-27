# Phase 2 API reference

Paths are relative to /api/v1. Protected requests use an Authorization bearer token. Swagger is available at /docs in development. The error body contains statusCode, message and requestId. Use JSON and include a unique request ID when tracing.

| Area | Routes |
| --- | --- |
| Authentication | POST /auth/register, /login, /refresh, /logout, /logout-all, /password, /forgot-password and /reset-password under /auth, plus GET /auth/me |
| Account | GET, PUT or DELETE /users/me, PUT /users/me/preferences, GET /users/me/sessions and DELETE /users/me/sessions/:id |
| Catalogue | GET /movies, /movies/:id, /movies/suggestions?q=Interstellar |
| Ratings | GET /users/me/ratings and /movies/:id/ratings, PUT or DELETE /movies/:id/rating |
| Reviews | GET /movies/:id/reviews, PUT or DELETE /movies/:id/review |
| Watchlists | GET or POST /users/me/watchlists, GET, PUT or DELETE /users/me/watchlists/:id, PUT or DELETE /users/me/watchlists/:listId/items/:id, GET /watchlists/:id for public lists |
| Favorites | GET /users/me/favorites, PUT or DELETE /users/me/favorites/:id |
| Interactions | POST /interactions with type VIEW or CLICK, canonicalId and UUID eventKey |
| Recommendations | POST /recommendations/me with a limit, and existing /similar and /personal under /recommendations |
| Operations | GET /health/live and /health/ready, protected ADMIN routes /admin/metrics and /admin/jobs, POST /admin/jobs/cleanup and /admin/jobs/:id/retry |

Register with email, displayName and password. Then log in with email and password. Keep the refresh cookie and send X-CineMatch: 1 and the allowed Origin on refresh. Login and refresh return accessToken and expiresIn. Account profile updates accept displayName, bio and trackViews. Preferences accept genre name and ISO language code arrays. A rating accepts a value from 0.5 to 5 in half-star increments. A review accepts content. A watchlist accepts name and isPublic and defaults to private.

```http
PUT /api/v1/movies/0/rating
Authorization: Bearer <access-token>
Content-Type: application/json

{"value":4.5}
```

```http
POST /api/v1/recommendations/me
Authorization: Bearer <access-token>
Content-Type: application/json

{"limit":10}
```

Use page and limit for paginated lists. The upper limit is 50. Catalogue filters combine genre, language, year and title substring q. The sort values are canonical, popular and newest. The after cursor is available for canonical sort only. Public reviews show display names and never expose account IDs or emails. Deactivation preserves stored contributions and revokes access.
