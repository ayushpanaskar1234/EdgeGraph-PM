# Security guide

- Keep `backend/.env`, the SQLite database, model artifacts, and `.recovery` out of Git and backups shared publicly.
- Use a unique high-entropy `AUTH_SECRET`; changing it invalidates OTP/session digests. Configure SMTP credentials with the provider's least privilege.
- Serve production only through HTTPS with `AUTH_COOKIE_SECURE=true` and exact allowed frontend origins. Do not expose the development server to the internet.
- Bootstrap or migrate an administrator through the local CLI. Administrator access uses a username and Argon2id-hashed password only; an administrator email cannot grant admin access by OTP. Store the single-use recovery code offline; protect its digest with the SQLite database.
- Viewer email OTP registration is configurable and disabled by default. When enabled, any verified email can read permitted physical monitoring history and reports. Review that data before enabling registration or exposing the app publicly.
- Only administrators can control acquisition or change settings. They may create or deactivate viewer accounts. Deactivation revokes sessions; the final active administrator cannot be deactivated or demoted through the API.
- Audit entries contain event type, actor, timestamp, result, and non-sensitive target IDs; they never contain OTPs or tokens.
- Before internet deployment, use a shared rate limiter, production email observability, reverse-proxy hardening, backup/restore testing, and an independent security review.
