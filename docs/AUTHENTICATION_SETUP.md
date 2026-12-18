# Authentication setup

## Login page (AUTH-003)

The sign-in page has separate USER LOGIN and ADMIN LOGIN tabs. Email verification uses six digit boxes with paste and keyboard navigation; administrators use username and password with a visibility control. The left panel shows the fixed five-machine demonstration graph and illustrative feature animations. It makes no monitoring-data request before authentication. The layout simplifies on tablets and phones, and animations pause when the tab is hidden or reduced motion is requested. No additional frontend dependency is required.

AUTH-002 has two sign-in methods: verified email OTP creates a read-only VIEWER session; an administrator uses a username and password. Public viewer registration is disabled by default. No admin password is supplied by this repository.

## Local configuration (Windows PowerShell)

From the `backend` directory, create an ignored `.env` and generate a strong server secret:

```powershell
Copy-Item .env.example .env
$bytes = [byte[]]::new(48)
[System.Security.Cryptography.RandomNumberGenerator]::Fill($bytes)
[Convert]::ToBase64String($bytes)
```

Paste the output into `AUTH_SECRET` in `backend/.env`. Set `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_FROM_EMAIL`, and `SMTP_SECURITY_MODE` for your email provider. Use `STARTTLS` or implicit `TLS` with the matching provider port. Do not paste secrets into chat or commit `.env`.

To allow automatic email-verified viewer registration, set `PUBLIC_VIEWER_REGISTRATION=true` in `.env`. With `false`, only viewers explicitly created by an administrator may request codes. **When true, anyone who controls an email address can read permitted monitoring history and exports.** Review the data before enabling it, especially before public deployment.

Authentication limits and audit retention can be configured with the `EDGEGRAPH_AUTH_*` values in `.env.example`. Limits persist in SQLite across backend restarts; HTTP 429 includes a retry time. System Settings → Security is visible only to administrators and previews records older than the retention period without deleting them. It also offers an explicit sign-out of all current sessions. See [Security guide](SECURITY_GUIDE.md) for safe secret and SMTP app-password rotation.

## Create or migrate an administrator

Run from `backend` after setting `AUTH_SECRET`:

```powershell
.\.venv\Scripts\python.exe scripts\create_admin.py
```

Enter full name, username, optional email, and a hidden password twice. The password must be at least 15 characters. Save the printed single-use recovery code offline. If an AUTH-001 OTP administrator already exists, its OTP admin sessions are revoked during migration. Set its credentials locally:

```powershell
.\.venv\Scripts\python.exe scripts\create_admin.py --migrate-admin
```

Enter its existing email, a new username and a hidden password. Legacy ENGINEER and OPERATOR accounts become read-only VIEWER accounts without deleting their records. An administrator email never grants admin access through OTP.

To reset an administrator password locally using the offline recovery code:

```powershell
.\.venv\Scripts\python.exe scripts\create_admin.py --reset-password
```

To create a replacement administrator after loss of access, use `--recover` and the same recovery code. Both operations rotate the recovery code after success. The `.recovery` digest file is Git-ignored; protect it and the SQLite database with local filesystem permissions.

## Manual verification

1. Start the API and frontend, open `http://127.0.0.1:5173`, and verify no monitoring data appears before sign-in.
2. Select **ADMIN LOGIN**, enter the local username/password, and verify acquisition controls and user management appear.
3. Sign out. Select **USER LOGIN**, request an OTP for a viewer email, check the actual mailbox, enter the code, and verify the READ-ONLY dashboard appears.
4. Confirm a viewer can open charts, graph, history, PDF and CSV exports, but cannot call simulation, hardware, threshold or account-modification APIs.
5. Deactivate the viewer as admin, then verify its session and notification WebSocket stop working. Test logout and browser refresh.

Automated tests mock SMTP. No real email delivery is claimed. For production, use HTTPS, `EDGEGRAPH_ENVIRONMENT=production`, `AUTH_COOKIE_SECURE=true`, and an exact `EDGEGRAPH_ALLOWED_FRONTEND_ORIGINS` value.

## Fresh-launch sign-in (TASK-021)

Run `./scripts/stop.ps1`, then `./scripts/start.ps1` to start a new backend instance. The new instance revokes previous login sessions and requires a new viewer OTP or administrator password sign-in. A page refresh or normal navigation during the same backend run preserves a valid session. Signing out revokes the current session and closes protected notification delivery. Remember me is no longer offered, and authentication/CSRF cookies have no browser persistence attribute. Some browsers restore session cookies when reopening a saved browser session; backend restart still rejects old tokens. An already running second API worker is unsupported because its startup would revoke the first worker's logins.
