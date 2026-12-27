# Security guardrails

This note is the publish checklist for Talent Chat. It records the protections already in the code, the checks to run before a public address goes live, and the guardrails still worth adding. It does not replace [TESTING.md](TESTING.md) or [publish_cloudflare.md](publish_cloudflare.md).

## Already in place

| Control | Where it lives |
| --- | --- |
| Public code cannot import recruiter modules | `api/app/public`, `test_boundary.py` |
| Public database role cannot read candidates, sessions, or the password hash | Postgres grants, `test_boundary.py`, `test_password.py` |
| Public jobs hide STAR, MOON, and RV ids, `external_req`, and admin tags | `api/app/public/routes.py`, `test_apply.py`, `test_public_pay.py` |
| Apply refuses a candidate without current TS/SCI and Full Scope Polygraph, and stores nothing | `api/app/careers_apply.py`, `test_apply.py` |
| Desk routes need a signed session cookie | `require_desk`, `test_prepublish.py` |
| Session cookie is HttpOnly and SameSite=Lax | `api/app/admin/routes.py` |
| Passwords are argon2 hashes | `api/app/admin/auth.py` |
| Eight failed sign-ins from one address lock that address for 15 minutes | `test_phase1_flows.py` |
| Recruiter accounts cannot delete, change settings, recrawl, ingest, export, or manage accounts | `test_roles.py` |
| Public chat, résumé check, and apply have per-address hourly limits | public routes and apply modules |
| Résumé library paths stay inside the mounted library | `library_folder`, `test_folder_ingest.py` |
| Upload types are PDF, DOC, DOCX, or TXT | `api/app/core/extract.py` |
| Public résumé check and apply stop at 8 MB | `resume_check.py`, `/public/apply` |
| Postgres is published only on `127.0.0.1:5432`. The Spark API is published only on `127.0.0.1:18000` | Compose files |
| Browser responses set `nosniff`, a referrer policy, and a permissions policy | `web/next.config.ts` |
| `/jobs` sets `frame-ancestors` | `web/middleware.ts` |
| A clone starts with empty local stores | [README.md](README.md) |

## Run before publishing

```bash
./scripts/test-project.sh
cd api && .venv/bin/pytest tests/test_prepublish.py -q
```

Then check the running site without submitting a real application:

1. Open `/jobs`. Confirm STAR, MOON, and RV ids are absent.
2. Open `/admin` while signed out. The page must send you to sign-in.
3. Confirm Postgres is not reachable from another machine.
4. Confirm `/admin` on the public address is behind Cloudflare Access, or is not published.

## Guardrails to add before a public launch

These are the highest-value protections that the current Spark stack does not fully provide.

1. **Put `/admin` behind an identity gate.** Tailscale Funnel publishes `/admin` to anyone who has the URL. The desk password is the only lock. Use Cloudflare Access, as in [publish_cloudflare.md](publish_cloudflare.md), or keep the desk off the public internet.

2. **Turn on HTTPS-only cookies.** Set `SESSION_SECURE=true` on any public host. The production Compose file already does this. The Spark file does not, because the LAN address is plain HTTP.

3. **Replace the example database passwords and session secret.** `.env.example` uses local defaults. A published host needs unique values in the private `.env`.

4. **Keep the desk off host networking when you can.** The Spark `web` service uses host network and listens on every interface. A cloud publish should use Caddy on 80 and 443 only, as in `docker-compose.prod.yml`.

5. **Treat the Docker socket as an admin control.** The Spark API mounts `/var/run/docker.sock` so Settings can switch local models. Anyone who can run commands in that container can control Docker on the host. Leave that mount off a public instance.

6. **Add a full Content-Security-Policy.** Today the site sets `frame-ancestors` on `/jobs` and a few browser headers. A public launch should also set `default-src`, `script-src`, and `connect-src` so a injected script cannot call another origin.

7. **Move rate limits out of process memory.** Chat, apply, and sign-in limits live in the API process or in Postgres for sign-in. A restart clears the in-memory counters. A public host should count in Redis or at the reverse proxy.

8. **Scan uploads and cap every write path.** Public apply now stops at 8 MB. Admin upload still follows the 10 MB extractor limit. A public launch should reject oversized admin uploads at the first read, and keep rejecting unexpected file types.

9. **Back up, then prove restore.** Keep nightly dumps off the app host. Restore into a scratch database before you need it. See [deploy.md](deploy.md) and [postgres.md](postgres.md).

10. **Watch sign-in failures and apply spikes.** The audit log already records denied logins. Alert on repeated 401 and 429 responses before a public launch.

## What not to publish

- `.env`, `secrets/`, database dumps, résumé libraries, and `docker-compose.override.yml`
- The Spark LAN or Tailscale address as the long-term public careers URL
- Default Compose passwords
- Candidate names, emails, phone numbers, or résumé files on any public route

A new install must start with empty stores. Do not restore this Spark’s database into a published copy.
