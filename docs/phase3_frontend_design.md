# Phase 3 frontend design

CineMatch uses React, TypeScript, React Router and a scoped dark theme. The main application renders the homepage, discovery, movie details, sign-in, registration, password reset, member recommendations, favorites, private watchlists, shared lists and account settings. The earlier preview remains reachable at /preview so its API contract and unchanged tests still have a concrete entry point.

```mermaid
flowchart LR
  Routes[Browser routes] --> Pages[Catalogue and member pages]
  Pages --> UI[Cards, notices and forms]
  Pages --> Data[Abortable API reads]
  Pages --> Session[In-memory access token and refresh]
  Data --> Backend[NestJS]
  Session --> Backend
```

The frontend displays real movie titles and optional artwork paths from PostgreSQL. It accepts only relative poster filenames and constructs TMDB CDN URLs. It never fetches an arbitrary host from a catalogue value. Poster errors show the title on a CSS backdrop. Cards use native links and lazy images. Browser screenshots use artwork fallbacks, so the repository screenshots contain no third-party posters.

Discovery uses URL filters, debounced suggestions with aborted stale requests, and bounded pages. Canonical ordering remains available. Recent browsing uses release year and then date. Imported catalogue means are reported out of 10, while CineMatch's user aggregate uses the 0.5–5 scale. Cast and crew are absent because the verified runtime catalogue contains no such fields. Preferences support genres, language codes and consent. Users can skip preferences and still receive the model's supported popularity fallback.

Auth uses the existing HttpOnly refresh cookie, a short access token held in memory and one refresh promise per tab. Session storage only records a boolean hint to restore a prior session on reload. Route guards wait for restoration. Retrying concurrent requests uses the single refreshed token. Shared links expose only lists marked public by their owner. Account deactivation and watchlist deletion require a user confirmation. An unavailable reset adapter is reported in the UI.

Page components live under frontend/src/cinema. Its UI utilities handle request cancellation, loading, title fallbacks, errors, navigation and pagination. The existing account provider and movie mutation controls support both entry points. Styles include visible keyboard focus, reduced motion support, collapsible mobile layouts and an error boundary.
