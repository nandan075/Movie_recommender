# Phase 2 authentication and security

```mermaid
sequenceDiagram
  Browser->>NestJS: Email and password
  NestJS->>PostgreSQL: Verify Argon2id and create session hash
  NestJS-->>Browser: Short access JWT and HttpOnly refresh cookie
  Browser->>NestJS: Bearer request
  NestJS->>PostgreSQL: Verify live session, account and role
  Browser->>NestJS: Refresh cookie, allowed Origin and X-CineMatch
  NestJS->>PostgreSQL: Compare and rotate, store spent digest
  NestJS-->>Browser: Rotated access JWT and refresh cookie
  Browser->>NestJS: Reused refresh token
  NestJS->>PostgreSQL: Revoke affected session family
```

Argon2id applies 19 MiB memory, two iterations and parallelism one. Access tokens default to ten minutes. Refresh tokens expire thirty days after session creation. The database stores SHA-256 digests of server-generated 256-bit tokens. Rotation preserves absolute expiry. Concurrent refreshes produce one winner. Reuse revokes the family, including access tokens bound to that session. The browser serializes refresh per tab. Multiple tabs can trigger reuse and require sign-in again.

Bridge origins with exact credentialed CORS. Refresh checks origin and a custom header. Production uses Secure, HttpOnly, SameSite=Strict cookies and HTTPS. Use sibling hosts within the same site. A Vercel preview origin on a different site needs a same-site proxy or custom domain for cookie refresh. Public registration accepts only the normal account role. User writes include owner IDs in their queries.

Input bodies are limited to 64 KiB. Helmet adds security headers. Express ignores forwarded addresses unless trusted proxy addresses or CIDRs are configured. Redis enforces auth request budgets. A lost Redis connection denies auth requests until it returns. Maintain private Redis access and configure additional gateway abuse controls for public use.

Development reset writes one-use tokens to the configured private DEV_MAIL_DIR. Keep this adapter within local and test environments. Disable it in production. Use a production mail adapter before offering production password reset. Treat the local mailbox files as credentials, restrict access and delete expired files under local retention policy. Successful reset and password change revoke active sessions. Registration and reset submission return a generic response.

Design references include the [OWASP password storage guide](https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html), [CSRF prevention guide](https://cheatsheetseries.owasp.org/cheatsheets/Cross-Site_Request_Forgery_Prevention_Cheat_Sheet.html) and [forgot password guide](https://cheatsheetseries.owasp.org/cheatsheets/Forgot_Password_Cheat_Sheet.html).
