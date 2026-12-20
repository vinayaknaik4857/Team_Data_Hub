# NEXUS Safety & Security Note

## Defense-in-Depth Architecture
1. **Authentication:** Google OAuth 2.0 / Microsoft Entra ID with RFC 7636 PKCE (`S256`), HMAC-SHA256 signed state tokens (10-min TTL), open-redirect sanitization, and opaque server-side sessions stored exclusively as SHA-256 hashes in PostgreSQL (`HttpOnly`, `SameSite=Lax`, `Secure` in staging/prod).
2. **CSRF Protection:** All state-changing authenticated endpoints require a constant-time-verified `X-CSRF-Token` header matched against the session's hashed CSRF token.
3. **Multi-Tenant Isolation:**
   - Centralised FastAPI RBAC (`backend/app/auth/permissions.py`) checks active org membership and team scope on every protected route.
   - PostgreSQL Row-Level Security (`ENABLE` + `FORCE ROW LEVEL SECURITY`) applies on all 20 tenant-owned tables under the non-superuser `nexus_app` role (`NOBYPASSRLS`).
   - RLS session variables use transaction-local `set_config(..., true)` so pooled connections never leak tenant context across requests.
   - Cross-organisation resource lookups return `404 Not Found` (preventing enumeration).
4. **Credential & Privacy Protection:**
   - Provider OAuth tokens are encrypted at rest with Fernet (`CredentialCipher`, key-versioned).
   - API projections and logs automatically redact `access_token`, `refresh_token`, `authorization`, `cookie`, `client_secret`, and `encrypted_credentials`.
   - Slack ingestion restricts collection to permitted public channels and stores **metadata + issue key references only**, omitting full sensitive message bodies.
5. **Immutability:** `audit_logs` has zero `UPDATE`/`DELETE` grants for `nexus_app`; `raw_records` allows column-level `UPDATE (is_latest)` only so original JSONB payloads cannot be silently overwritten.
6. **Zero-Trust AI Analytics:** Natural-language questions map strictly to allow-listed parameterized read-only templates over `WITH (security_invoker = true)` views (`ai_v_*`), validated by `backend/app/ai/validator.py`, and executed under the dedicated `nexus_ai_ro` role (`default_transaction_read_only = on`, `statement_timeout = '3000ms'`, `LIMIT <= 100`).
7. **Production Configuration Fail-Fast:** `Settings.enforce_production_safety` refuses to start in `staging`/`production` if `ENABLE_DEV_AUTH=true`, `SESSION_COOKIE_SECURE=false`, `SESSION_SECRET` is weak/default, or `CREDENTIAL_ENCRYPTION_KEY` is missing.
